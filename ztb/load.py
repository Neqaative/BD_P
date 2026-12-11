"""Load the generated CSV files into one engine (baseline schema, no secondary indexes).

Usage:  python -m ztb.load --engine postgres --size XS
"""
import argparse
import time
from decimal import Decimal

import pandas as pd

from . import config, db

DATES = {
    "customers": ["birth_date", "created_at"], "kyc_verifications": ["submitted_at", "verified_at"],
    "accounts": ["opened_at"], "cards": ["expiry_date", "issued_at"], "fx_rates": ["rate_date"],
    "transactions": ["created_at"], "ledger_entries": ["booked_at"], "fraud_alerts": ["created_at"],
}
NULLABLE_INT = {"transactions": {"card_id": "Int64", "merchant_id": "Int64"}, "merchants": {"mcc": str}, "customers": {"phone": str}}
CHUNK = 200_000


def read(size, table, **kw):
    dates = [c for c in DATES.get(table, []) if "usecols" not in kw or c in kw["usecols"]]
    return pd.read_csv(config.data_path(size) / f"{table}.csv", keep_default_na=False, na_values=[r"\N"],
                       parse_dates=dates, dtype=NULLABLE_INT.get(table), **kw)


def clean(df):
    """pandas -> plain Python values, NaN/NaT -> None."""
    return df.astype(object).where(df.notna(), None)


def dec(series):
    return [None if v is None else Decimal(str(v)) for v in series]


def denormalized_transactions(size, chunksize=CHUNK):
    """Yield (transactions chunk joined with dimensions, matching ledger chunk)."""
    acc = read(size, "accounts", usecols=["account_id", "customer_id"])
    cust = read(size, "customers", usecols=["customer_id", "segment", "country_code"]).rename(
        columns={"segment": "customer_segment", "country_code": "customer_country"})
    cards = read(size, "cards", usecols=["card_id", "brand", "card_type"]).rename(columns={"brand": "card_brand"})
    merch = read(size, "merchants", usecols=["merchant_id", "name", "mcc", "country_code"]).rename(
        columns={"name": "merchant_name", "mcc": "merchant_mcc", "country_code": "merchant_country"})
    dims = acc.merge(cust, on="customer_id")
    ledger_iter = read(size, "ledger_entries", chunksize=2 * chunksize)
    for tx in read(size, "transactions", chunksize=chunksize):
        tx = (tx.merge(dims, on="account_id", how="left")
                .merge(cards, on="card_id", how="left")
                .merge(merch, on="merchant_id", how="left"))
        yield tx, next(ledger_iter)


# ====================================================================== relational
def load_postgres(size):
    conn = db.pg_connect()
    db.pg_create_schema(conn)
    with conn.cursor() as cur:
        for t in db.RELATIONAL_TABLES:
            path = config.data_path(size) / f"{t}.csv"
            cols = path.open(encoding="utf-8").readline().strip()
            t0 = time.time()
            with path.open("rb") as f, cur.copy(
                    f"COPY {t} ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '\\N')") as cp:
                while data := f.read(1 << 20):
                    cp.write(data)
            conn.commit()
            print(f"  {t:<18} {time.time() - t0:6.1f}s")
    conn.autocommit = True
    conn.execute("VACUUM ANALYZE")
    conn.close()


def load_mysql(size):
    conn = db.mysql_connect()
    db.mysql_create_schema(conn)
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    cur.execute("SET UNIQUE_CHECKS = 0")
    for t in db.RELATIONAL_TABLES:
        path = config.data_path(size) / f"{t}.csv"
        cols = path.open(encoding="utf-8").readline().strip()
        t0 = time.time()
        cur.execute(f"LOAD DATA LOCAL INFILE '{path.as_posix()}' INTO TABLE {t} "
                    "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n' "
                    f"IGNORE 1 LINES ({cols})")
        conn.commit()
        print(f"  {t:<18} {time.time() - t0:6.1f}s")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    cur.execute("SET UNIQUE_CHECKS = 1")
    cur.execute("ANALYZE TABLE " + ", ".join(db.RELATIONAL_TABLES))
    cur.fetchall()
    conn.close()


# ====================================================================== Cassandra
def load_cassandra(size):
    from cassandra.concurrent import execute_concurrent_with_args
    db.cassandra_create_schema()
    s = db.cassandra_connect()

    def put(cql, rows, label):
        t0 = time.time()
        stmt = s.prepare(cql)
        rows = list(rows)
        for i in range(0, len(rows), 50_000):
            for ok, res in execute_concurrent_with_args(s, stmt, rows[i:i + 50_000], concurrency=128,
                                                        raise_on_first_error=True):
                pass
        print(f"  {label:<32} {len(rows):>10,} rows {time.time() - t0:6.1f}s")

    kyc = read(size, "kyc_verifications").sort_values("submitted_at").drop_duplicates("customer_id", keep="last")
    cu = clean(read(size, "customers").merge(kyc[["customer_id", "status", "risk_level"]], on="customer_id",
                                             how="left"))
    cu["birth_date"] = [d.date() for d in cu["birth_date"]]
    put("INSERT INTO customers (customer_id, first_name, last_name, email, phone, birth_date, country_code, "
        "segment, kyc_status, kyc_risk, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        cu[["customer_id", "first_name", "last_name", "email", "phone", "birth_date", "country_code", "segment",
            "status", "risk_level", "created_at"]].itertuples(index=False, name=None), "customers")

    a = clean(read(size, "accounts"))
    a["balance"], a["credit_limit"] = dec(a["balance"]), dec(a["credit_limit"])
    put("INSERT INTO accounts_by_customer (customer_id, account_id, iban, currency_code, balance, credit_limit, "
        "status, opened_at) VALUES (?,?,?,?,?,?,?,?)",
        a[["customer_id", "account_id", "iban", "currency_code", "balance", "credit_limit", "status",
           "opened_at"]].itertuples(index=False, name=None), "accounts_by_customer")

    c = clean(read(size, "cards"))
    c["expiry_date"] = [d.date() for d in c["expiry_date"]]
    put("INSERT INTO cards_by_account (account_id, card_id, pan_masked, brand, card_type, status, expiry_date, "
        "issued_at) VALUES (?,?,?,?,?,?,?,?)",
        c[["account_id", "card_id", "pan_masked", "brand", "card_type", "status", "expiry_date",
           "issued_at"]].itertuples(index=False, name=None), "cards_by_account")

    m = clean(read(size, "merchants"))
    put("INSERT INTO merchants (merchant_id, name, mcc, country_code, city) VALUES (?,?,?,?,?)",
        m.itertuples(index=False, name=None), "merchants")

    fx = clean(read(size, "fx_rates"))
    fx["rate_date"], fx["rate"] = [d.date() for d in fx["rate_date"]], dec(fx["rate"])
    put("INSERT INTO fx_rates_by_pair (base_currency, quote_currency, rate_date, rate) VALUES (?,?,?,?)",
        fx.itertuples(index=False, name=None), "fx_rates_by_pair")

    for tx, ledger in denormalized_transactions(size):
        tx = clean(tx)
        for col in ["amount", "amount_base", "fee"]:
            tx[col] = dec(tx[col])
        tx["month"] = [d.strftime("%Y-%m") for d in tx["created_at"]]
        tx["day"] = [d.date() for d in tx["created_at"]]
        put("INSERT INTO transactions_by_id (transaction_id, account_id, customer_id, card_id, merchant_id, "
            "merchant_country, channel, amount, currency_code, amount_base, fee, status, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            tx[["transaction_id", "account_id", "customer_id", "card_id", "merchant_id", "merchant_country",
                "channel", "amount", "currency_code", "amount_base", "fee", "status",
                "created_at"]].itertuples(index=False, name=None), "transactions_by_id")
        put("INSERT INTO transactions_by_account_month (account_id, month, created_at, transaction_id, amount, "
            "currency_code, amount_base, fee, status, channel, card_id, card_type, card_brand, merchant_name, "
            "merchant_country, merchant_mcc, customer_segment, customer_country) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            tx[["account_id", "month", "created_at", "transaction_id", "amount", "currency_code", "amount_base",
                "fee", "status", "channel", "card_id", "card_type", "card_brand", "merchant_name",
                "merchant_country", "merchant_mcc", "customer_segment",
                "customer_country"]].itertuples(index=False, name=None), "transactions_by_account_month")
        withm = tx[tx["merchant_country"].notna()]
        put("INSERT INTO volume_by_merchant_country_day (merchant_country, day, transaction_id, amount_base) "
            "VALUES (?,?,?,?)",
            withm[["merchant_country", "day", "transaction_id", "amount_base"]].itertuples(index=False, name=None),
            "volume_by_merchant_country_day")
        lg = clean(ledger)
        lg["amount"] = dec(lg["amount"])
        put("INSERT INTO ledger_by_transaction (transaction_id, entry_id, account_id, direction, entry_type, "
            "amount, booked_at) VALUES (?,?,?,?,?,?,?)",
            lg[["transaction_id", "entry_id", "account_id", "direction", "entry_type", "amount",
                "booked_at"]].itertuples(index=False, name=None), "ledger_by_transaction")

    for fa in read(size, "fraud_alerts", chunksize=CHUNK):
        fa = clean(fa)
        fa["day"], fa["score"] = [d.date() for d in fa["created_at"]], dec(fa["score"])
        put("INSERT INTO fraud_alerts_by_day (day, score, alert_id, transaction_id, rule_code, status, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            fa[["day", "score", "alert_id", "transaction_id", "rule_code", "status",
                "created_at"]].itertuples(index=False, name=None), "fraud_alerts_by_day")
    s.cluster.shutdown()


# ====================================================================== MongoDB
def load_mongo(size):
    mdb = db.mongo_connect()
    mdb.client.drop_database(config.MONGO["db"])
    mdb = db.mongo_connect()

    def put(coll, docs):
        t0 = time.time()
        for i in range(0, len(docs), 10_000):
            mdb[coll].insert_many(docs[i:i + 10_000], ordered=False)
        print(f"  {coll:<14} {len(docs):>10,} docs {time.time() - t0:6.1f}s")

    def records(df):
        return clean(df).to_dict("records")

    # customers with embedded kyc, accounts and cards
    kyc = read(size, "kyc_verifications")
    kyc_by = {k: [{x: v for x, v in r.items() if x != "customer_id"} for r in records(g)]
              for k, g in kyc.groupby("customer_id")}
    cards = read(size, "cards")
    cards_by = {k: [{x: v for x, v in r.items() if x != "account_id"} for r in records(g)]
                for k, g in cards.groupby("account_id")}
    accounts = read(size, "accounts")
    acc_by = {}
    for r in records(accounts):
        cid = r.pop("customer_id")
        r["cards"] = cards_by.get(r["account_id"], [])
        acc_by.setdefault(cid, []).append(r)
    docs = []
    for r in records(read(size, "customers")):
        r["_id"] = r.pop("customer_id")
        r["kyc"], r["accounts"] = kyc_by.get(r["_id"], []), acc_by.get(r["_id"], [])
        docs.append(r)
    put("customers", docs)

    put("merchants", [{"_id": r.pop("merchant_id"), **r} for r in records(read(size, "merchants"))])
    fx = records(read(size, "fx_rates"))
    put("fx_rates", [{"_id": f"{r['base_currency']}-{r['quote_currency']}-{r['rate_date']:%Y-%m-%d}", **r}
                     for r in fx])

    for tx, ledger in denormalized_transactions(size):
        lg_by = {}
        for r in records(ledger):
            lg_by.setdefault(r.pop("transaction_id"), []).append(r)
        docs = []
        for r in records(tx):
            docs.append({
                "_id": r["transaction_id"], "account_id": r["account_id"], "channel": r["channel"],
                "amount": r["amount"], "currency_code": r["currency_code"], "amount_base": r["amount_base"],
                "fee": r["fee"], "status": r["status"], "created_at": r["created_at"],
                "customer": {"customer_id": r["customer_id"], "segment": r["customer_segment"],
                             "country_code": r["customer_country"]},
                "card": None if r["card_id"] is None else
                {"card_id": r["card_id"], "brand": r["card_brand"], "card_type": r["card_type"]},
                "merchant": None if r["merchant_id"] is None else
                {"merchant_id": r["merchant_id"], "name": r["merchant_name"], "mcc": r["merchant_mcc"],
                 "country_code": r["merchant_country"]},
                "ledger": lg_by.get(r["transaction_id"], []),
            })
        put("transactions", docs)

    for fa in read(size, "fraud_alerts", chunksize=CHUNK):
        put("fraud_alerts", [{"_id": r.pop("alert_id"), **r} for r in records(fa)])


LOADERS = {"postgres": load_postgres, "mysql": load_mysql, "cassandra": load_cassandra, "mongo": load_mongo}


def load(engine, size):
    if not (config.data_path(size) / "meta.json").exists():
        raise SystemExit(f"No data for size {size}: run  python -m ztb.generate --size {size}")
    t0 = time.time()
    print(f"Loading {size} into {engine} ...")
    LOADERS[engine](size)
    print(f"Loaded {size} into {engine} in {time.time() - t0:.1f}s")
    return time.time() - t0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=config.ENGINES, required=True)
    ap.add_argument("--size", choices=config.SIZES, default="XS")
    a = ap.parse_args()
    load(a.engine, a.size)
