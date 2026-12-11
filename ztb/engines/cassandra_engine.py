"""24 CRUD scenarios for Apache Cassandra (query-driven, denormalized model).

There are no JOINs, FKs or cascades: the application has to maintain every
denormalized copy itself. That cost is exactly what C2/U1/U5/D1/D4 measure.
"""
from decimal import Decimal

from cassandra.concurrent import execute_concurrent_with_args
from cassandra.query import BatchStatement, BatchType

from .. import config, db


def D(v):
    return None if v is None else Decimal(str(v))


TX_ID_COLS = ["transaction_id", "account_id", "customer_id", "card_id", "merchant_id", "merchant_country",
              "channel", "amount", "currency_code", "amount_base", "fee", "status", "created_at"]
TX_AM_COLS = ["account_id", "month", "created_at", "transaction_id", "amount", "currency_code", "amount_base",
              "fee", "status", "channel", "card_id", "card_type", "card_brand", "merchant_name",
              "merchant_country", "merchant_mcc", "customer_segment", "customer_country"]
MONEY = {"amount", "amount_base", "fee"}


def ins(table, cols):
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"


class Cassandra:
    def __init__(self):
        self.s = db.cassandra_connect()
        self._prep = {}
        self.tracing = False
        self.traces = []

    # ---------------------------------------------------------------- helpers
    def p(self, cql):
        if cql not in self._prep:
            self._prep[cql] = self.s.prepare(cql)
        return self._prep[cql]

    def x(self, cql, args=()):
        trace = self.tracing and len(self.traces) < 4
        rs = self.s.execute(self.p(cql), args, trace=trace)
        rows = list(rs)
        if trace:
            t = rs.get_query_trace(max_wait_sec=10)
            lines = [f"-- {cql}", f"   duration: {t.duration}  coordinator: {t.coordinator}"]
            lines += [f"   [{e.source_elapsed}] {e.description}" for e in t.events]
            self.traces.append("\n".join(lines))
        return rows

    def many(self, cql, arg_list):
        if arg_list:
            execute_concurrent_with_args(self.s, self.p(cql), arg_list, concurrency=64,
                                         raise_on_first_error=True)
        return len(arg_list)

    @staticmethod
    def tx_rows(t):
        t = dict(t, month=t["created_at"].strftime("%Y-%m"), day=t["created_at"].date())
        by_id = tuple(D(t[c]) if c in MONEY else t[c] for c in TX_ID_COLS)
        by_am = tuple(D(t[c]) if c in MONEY else t[c] for c in TX_AM_COLS)
        vol = (t["merchant_country"], t["day"], t["transaction_id"], D(t["amount_base"]))
        return by_id, by_am, vol

    INS_BY_ID = ins("transactions_by_id", TX_ID_COLS)
    INS_BY_AM = ins("transactions_by_account_month", TX_AM_COLS)
    INS_VOL = ins("volume_by_merchant_country_day", ["merchant_country", "day", "transaction_id", "amount_base"])
    INS_LEDGER = ins("ledger_by_transaction", ["transaction_id", "entry_id", "account_id", "direction",
                                               "entry_type", "amount", "booked_at"])

    @staticmethod
    def ledger_row(e):
        return (e["transaction_id"], e["entry_id"], e["account_id"], e["direction"], e["entry_type"],
                D(e["amount"]), e["booked_at"])

    def tx_keys(self, ids):
        """transaction_id -> (account_id, created_at, merchant_country) for the given ids."""
        out = []
        for i in ids:
            r = self.x("SELECT transaction_id, account_id, created_at, merchant_country FROM transactions_by_id "
                       "WHERE transaction_id = ?", (i,))
            out += r
        return out

    def delete_txs(self, keys):
        self.many("DELETE FROM transactions_by_id WHERE transaction_id = ?", [(k.transaction_id,) for k in keys])
        self.many("DELETE FROM transactions_by_account_month WHERE account_id = ? AND month = ? "
                  "AND created_at = ? AND transaction_id = ?",
                  [(k.account_id, k.created_at.strftime("%Y-%m"), k.created_at, k.transaction_id) for k in keys])
        self.many("DELETE FROM volume_by_merchant_country_day WHERE merchant_country = ? AND day = ? "
                  "AND transaction_id = ?",
                  [(k.merchant_country, k.created_at.date(), k.transaction_id) for k in keys if k.merchant_country])
        self.many("DELETE FROM ledger_by_transaction WHERE transaction_id = ?", [(k.transaction_id,) for k in keys])
        return len(keys)

    def set_status(self, rows, status):
        """rows need transaction_id, account_id, created_at."""
        self.many("UPDATE transactions_by_id SET status = ? WHERE transaction_id = ?",
                  [(status, r.transaction_id) for r in rows])
        self.many("UPDATE transactions_by_account_month SET status = ? WHERE account_id = ? AND month = ? "
                  "AND created_at = ? AND transaction_id = ?",
                  [(status, r.account_id, r.created_at.strftime("%Y-%m"), r.created_at, r.transaction_id)
                   for r in rows])
        return len(rows)

    # ---------------------------------------------------------------- scenarios
    def run(self, sid, p):
        return getattr(self, sid)(p)

    def C1(self, p):
        self.x("INSERT INTO customers (customer_id, first_name, last_name, email, phone, birth_date, country_code, "
               "segment, kyc_status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
               (p["customer_id"], p["first_name"], p["last_name"], p["email"], p["phone"], p["birth_date"],
                p["country_code"], p["segment"], "PENDING", p["created_at"]))
        return 1

    def C2(self, p):  # one logical insert = 3 physical writes (denormalized copies)
        a, b, c = self.tx_rows(p)
        self.x(self.INS_BY_ID, a)
        self.x(self.INS_BY_AM, b)
        self.x(self.INS_VOL, c)
        return 1

    def C3(self, p):
        rows = [self.tx_rows(t) for t in p["rows"]]
        self.many(self.INS_BY_ID, [r[0] for r in rows])
        self.many(self.INS_BY_AM, [r[1] for r in rows])
        self.many(self.INS_VOL, [r[2] for r in rows])
        return len(rows)

    def C4(self, p):  # atomic: LOGGED batch across the 3 tx tables + ledger
        a, b, c = self.tx_rows(p["tx"])
        batch = BatchStatement(batch_type=BatchType.LOGGED)
        batch.add(self.p(self.INS_BY_ID), a)
        batch.add(self.p(self.INS_BY_AM), b)
        batch.add(self.p(self.INS_VOL), c)
        for e in p["ledger"]:
            batch.add(self.p(self.INS_LEDGER), self.ledger_row(e))
        self.s.execute(batch, trace=self.tracing)
        return 3

    def C5(self, p):
        return self.many(self.INS_LEDGER, [self.ledger_row(e) for e in p["rows"]])

    def C6(self, p):
        self.x("INSERT INTO fraud_alerts_by_day (day, score, alert_id, transaction_id, rule_code, status, "
               "created_at) VALUES (?,?,?,?,?,?,?)",
               (p["created_at"].date(), D(p["score"]), p["alert_id"], p["transaction_id"], p["rule_code"],
                p["status"], p["created_at"]))
        return 1

    def R1(self, p):
        return len(self.x("SELECT * FROM transactions_by_id WHERE transaction_id = ?", (p["transaction_id"],)))

    def R2(self, p):  # newest first: walk month partitions backwards until 50 rows
        rows = []
        for m in range(12, 0, -1):
            rows += self.x("SELECT * FROM transactions_by_account_month WHERE account_id = ? AND month = ? "
                           "LIMIT ?", (p["account_id"], f"{config.YEAR}-{m:02d}", 50 - len(rows)))
            if len(rows) >= 50:
                break
        return len(rows)

    def R3(self, p):  # non-key filter: full scan (phase A) or SAI (phase B)
        return len(self.x("SELECT * FROM transactions_by_id WHERE status = ? AND created_at >= ? "
                          "AND created_at < ? ALLOW FILTERING", (p["status"], p["from"], p["to"])))

    def R4(self, p):  # the "JOIN" is precomputed: one partition read
        return len(self.x("SELECT * FROM transactions_by_account_month WHERE account_id = ? AND month = ?",
                          (p["account_id"], p["month"])))

    def R5(self, p):
        return len(self.x("SELECT day, SUM(amount_base) AS volume, COUNT(*) AS cnt "
                          "FROM volume_by_merchant_country_day WHERE merchant_country = ? AND day IN ? "
                          "GROUP BY merchant_country, day", (p["country"], p["days"])))

    def R6(self, p):
        return len(self.x("SELECT * FROM fraud_alerts_by_day WHERE day IN ? AND score > ? AND status = 'OPEN' "
                          "ALLOW FILTERING", (p["days"], D(p["min_score"]))))

    def U1(self, p):  # read the keys of the second copy, then update both copies
        rows = self.x("SELECT transaction_id, account_id, created_at FROM transactions_by_id "
                      "WHERE transaction_id = ?", (p["transaction_id"],))
        return self.set_status(rows, p["status"])

    def U2(self, p):  # read-modify-write (no atomic decrement for decimal; LWT would be needed for safety)
        r = self.x("SELECT balance FROM accounts_by_customer WHERE customer_id = ? AND account_id = ?",
                   (p["customer_id"], p["account_id"]))
        if not r:
            return 0
        self.x("UPDATE accounts_by_customer SET balance = ? WHERE customer_id = ? AND account_id = ?",
               (r[0].balance - D(p["delta"]), p["customer_id"], p["account_id"]))
        return 1

    def U3(self, p):
        rows = self.x("SELECT transaction_id, account_id, created_at FROM transactions_by_id WHERE status = ? "
                      "AND created_at >= ? AND created_at < ? ALLOW FILTERING", ("PENDING", p["from"], p["to"]))
        return self.set_status(rows, "EXPIRED")

    def U4(self, p):
        n = 0
        for a in self.x("SELECT account_id FROM accounts_by_customer WHERE customer_id = ?", (p["customer_id"],)):
            cards = self.x("SELECT card_id FROM cards_by_account WHERE account_id = ?", (a.account_id,))
            n += self.many("UPDATE cards_by_account SET status = 'BLOCKED' WHERE account_id = ? AND card_id = ?",
                           [(a.account_id, c.card_id) for c in cards])
        return n

    def U5(self, p):  # 1 row in RDBMS = every denormalized transaction copy here
        self.x("UPDATE customers SET segment = ? WHERE customer_id = ?", (p["segment"], p["customer_id"]))
        n = 1
        for a in self.x("SELECT account_id FROM accounts_by_customer WHERE customer_id = ?", (p["customer_id"],)):
            for m in range(1, 13):
                month = f"{config.YEAR}-{m:02d}"
                rows = self.x("SELECT created_at, transaction_id FROM transactions_by_account_month "
                              "WHERE account_id = ? AND month = ?", (a.account_id, month))
                n += self.many("UPDATE transactions_by_account_month SET customer_segment = ? WHERE account_id = ? "
                               "AND month = ? AND created_at = ? AND transaction_id = ?",
                               [(p["segment"], a.account_id, month, r.created_at, r.transaction_id) for r in rows])
        return n

    def U6(self, p):
        rows = self.x("SELECT score, alert_id FROM fraud_alerts_by_day WHERE day = ? AND rule_code = ? "
                      "AND status = 'OPEN' ALLOW FILTERING", (p["day"], p["rule_code"]))
        return self.many("UPDATE fraud_alerts_by_day SET status = 'DISMISSED' WHERE day = ? AND score = ? "
                         "AND alert_id = ?", [(p["day"], r.score, r.alert_id) for r in rows])

    def D1(self, p):  # no cascade: delete every copy + ledger by hand (alerts stay orphaned)
        return self.delete_txs(self.tx_keys([p["transaction_id"]]))

    def D2(self, p):  # partition per day: one partition delete
        self.x("DELETE FROM fraud_alerts_by_day WHERE day = ?", (p["day"],))
        return 1

    def D3(self, p):  # delete card + ON DELETE SET NULL emulation on both tx copies
        self.x("DELETE FROM cards_by_account WHERE account_id = ? AND card_id = ?", (p["account_id"], p["card_id"]))
        rows = self.x("SELECT transaction_id, account_id, created_at FROM transactions_by_id WHERE card_id = ? "
                      "ALLOW FILTERING", (p["card_id"],))
        self.many("UPDATE transactions_by_id SET card_id = null WHERE transaction_id = ?",
                  [(r.transaction_id,) for r in rows])
        self.many("UPDATE transactions_by_account_month SET card_id = null, card_type = null, card_brand = null "
                  "WHERE account_id = ? AND month = ? AND created_at = ? AND transaction_id = ?",
                  [(r.account_id, r.created_at.strftime("%Y-%m"), r.created_at, r.transaction_id) for r in rows])
        return 1 + len(rows)

    def D4(self, p):  # manual "cascade" through every table
        n = 0
        for a in self.x("SELECT account_id FROM accounts_by_customer WHERE customer_id = ?", (p["customer_id"],)):
            keys = []
            for m in range(1, 13):
                keys += self.x("SELECT transaction_id, account_id, created_at, merchant_country "
                               "FROM transactions_by_account_month WHERE account_id = ? AND month = ?",
                               (a.account_id, f"{config.YEAR}-{m:02d}"))
            n += self.delete_txs(keys)
            self.x("DELETE FROM cards_by_account WHERE account_id = ?", (a.account_id,))
        self.x("DELETE FROM accounts_by_customer WHERE customer_id = ?", (p["customer_id"],))
        self.x("DELETE FROM customers WHERE customer_id = ?", (p["customer_id"],))
        return n + 1

    def D5(self, p):
        return self.many("DELETE FROM fx_rates_by_pair WHERE base_currency = 'EUR' AND quote_currency = ? "
                         "AND rate_date = ?", [(q, p["rate_date"]) for q in p["quotes"]])

    def D6(self, p):
        keys = []
        for i in range(0, len(p["ids"]), 100):
            rs = execute_concurrent_with_args(
                self.s, self.p("SELECT transaction_id, account_id, created_at, merchant_country "
                               "FROM transactions_by_id WHERE transaction_id = ?"),
                [(i_,) for i_ in p["ids"][i:i + 100]], concurrency=64, raise_on_first_error=True)
            for ok, res in rs:
                keys += list(res)
        return self.delete_txs(keys)

    # ---------------------------------------------------------------- plans / indexes
    def explain(self, sid, p):
        """Cassandra has no EXPLAIN: run the scenario with TRACING ON and keep the traces."""
        self.tracing, self.traces = True, []
        try:
            self.run(sid, p)
        finally:
            self.tracing = False
        return "\n\n".join(self.traces) or "(only concurrent/batch statements - no per-statement trace)"

    def create_indexes(self):
        db.cassandra_create_indexes(self.s)

    def drop_indexes(self):
        db.cassandra_drop_indexes(self.s)

    def close(self):
        self.s.cluster.shutdown()
