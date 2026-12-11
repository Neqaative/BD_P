"""Deterministic data generator -> one CSV per relational table.

The same CSV files feed all four engines (NoSQL loaders denormalize them).
NULL is written as \\N, which both PostgreSQL COPY and MySQL LOAD DATA understand.

Usage:  python -m ztb.generate --size XS
"""
import argparse
import json
import time

import numpy as np
import pandas as pd

from . import config, refdata as R

CHUNK = 1_000_000
DT_FMT = "%Y-%m-%d %H:%M:%S"
YEAR_START = np.datetime64(f"{config.YEAR}-01-01T00:00:00", "s")
YEAR_SECONDS = 365 * 86_400


def pick(rng, spec, n):
    values, probs = spec
    return rng.choice(values, size=n, p=probs)


def weighted(rng, rows, value_idx, weight_idx, n):
    w = np.array([r[weight_idx] for r in rows], dtype=float)
    return rng.choice([r[value_idx] for r in rows], size=n, p=w / w.sum())


def rand_dt(rng, n, start="2018-01-01", days=7 * 365):
    base = np.datetime64(f"{start}T00:00:00", "s")
    return base + rng.integers(0, days * 86_400, n).astype("timedelta64[s]")


def write(df: pd.DataFrame, path, header=True, mode="w"):
    df.to_csv(path, index=False, header=header, mode=mode, na_rep=r"\N", date_format=DT_FMT,
              lineterminator="\n")


def generate(size: str):
    t0 = time.time()
    rng = np.random.default_rng(config.SEED)
    c = config.counts(size)
    out = config.data_path(size)
    n_cust, n_acc, n_cards, n_merch, n_tx = (c["customers"], c["accounts"], c["cards"],
                                             c["merchants"], c["transactions"])

    # ---------- dictionaries ----------
    write(pd.DataFrame([(r[0], r[1], r[2], r[3]) for r in R.COUNTRIES],
                       columns=["country_code", "name", "region", "is_high_risk"]), out / "countries.csv")
    write(pd.DataFrame([(r[0], r[1], r[2]) for r in R.CURRENCIES],
                       columns=["currency_code", "name", "minor_units"]), out / "currencies.csv")
    eur_rate = {r[0]: r[3] for r in R.CURRENCIES}

    # ---------- customers ----------
    ids = np.arange(1, n_cust + 1)
    customers = pd.DataFrame({
        "customer_id": ids,
        "first_name": rng.choice(R.FIRST_NAMES, n_cust),
        "last_name": rng.choice(R.LAST_NAMES, n_cust),
        "email": [f"c{i}@mail.example" for i in ids],
        "phone": [f"+48{n:09d}" for n in rng.integers(500_000_000, 899_999_999, n_cust)],
        "birth_date": (np.datetime64("1950-01-01") + rng.integers(0, 56 * 365, n_cust).astype("timedelta64[D]")),
        "country_code": weighted(rng, R.COUNTRIES, 0, 4, n_cust),
        "segment": pick(rng, R.SEGMENTS, n_cust),
        "created_at": rand_dt(rng, n_cust),
    })
    write(customers, out / "customers.csv")

    # ---------- kyc ----------
    n_kyc = c["kyc_verifications"]
    kyc_cust = np.concatenate([ids, rng.integers(1, n_cust + 1, n_kyc - n_cust)])
    submitted = rand_dt(rng, n_kyc)
    kyc_status = pick(rng, R.KYC_STATUSES, n_kyc)
    verified = pd.Series(submitted + rng.integers(3600, 5 * 86_400, n_kyc).astype("timedelta64[s]"))
    verified[kyc_status == "PENDING"] = pd.NaT
    write(pd.DataFrame({
        "kyc_id": np.arange(1, n_kyc + 1),
        "customer_id": kyc_cust,
        "document_type": pick(rng, R.KYC_DOCS, n_kyc),
        "document_number": [f"AB{n:07d}" for n in rng.integers(0, 9_999_999, n_kyc)],
        "status": kyc_status,
        "risk_level": pick(rng, R.RISK_LEVELS, n_kyc),
        "submitted_at": submitted,
        "verified_at": verified,
    }), out / "kyc_verifications.csv")

    # ---------- accounts ----------
    acc_ids = np.arange(1, n_acc + 1)
    acc_cust = np.concatenate([ids, rng.integers(1, n_cust + 1, n_acc - n_cust)])
    write(pd.DataFrame({
        "account_id": acc_ids,
        "customer_id": acc_cust,
        "iban": [f"PL{i:026d}" for i in acc_ids],
        "currency_code": rng.choice(["PLN", "EUR", "USD", "GBP"], n_acc, p=[0.6, 0.25, 0.1, 0.05]),
        "balance": np.round(rng.lognormal(8, 1.5, n_acc), 2),
        "credit_limit": rng.choice([0, 1000, 5000, 20000], n_acc, p=[0.6, 0.2, 0.15, 0.05]).astype(float),
        "status": pick(rng, R.ACCOUNT_STATUSES, n_acc),
        "opened_at": rand_dt(rng, n_acc),
    }), out / "accounts.csv")

    # ---------- cards ----------
    # card k (k <= n_acc) is the primary card of account k; the rest are extra cards.
    card_ids = np.arange(1, n_cards + 1)
    card_acc = np.concatenate([acc_ids, rng.integers(1, n_acc + 1, n_cards - n_acc)])
    extra_card = np.zeros(n_acc + 1, dtype=np.int64)
    extra_card[card_acc[n_acc:]] = card_ids[n_acc:]
    brands = pick(rng, R.CARD_BRANDS, n_cards)
    prefix = np.select([brands == "VISA", brands == "MASTERCARD"], ["411111", "555555"], "378282")
    write(pd.DataFrame({
        "card_id": card_ids,
        "account_id": card_acc,
        "pan_masked": [f"{p}******{n:04d}" for p, n in zip(prefix, rng.integers(0, 9999, n_cards))],
        "brand": brands,
        "card_type": pick(rng, R.CARD_TYPES, n_cards),
        "status": pick(rng, R.CARD_STATUSES, n_cards),
        "expiry_date": np.datetime64("2026-01-31") + rng.integers(0, 5 * 365, n_cards).astype("timedelta64[D]"),
        "issued_at": rand_dt(rng, n_cards),
    }), out / "cards.csv")

    # ---------- merchants ----------
    m_ids = np.arange(1, n_merch + 1)
    cities = rng.choice(R.CITIES, n_merch)
    write(pd.DataFrame({
        "merchant_id": m_ids,
        "name": [f"{c_} {w} {i}" for c_, w, i in zip(cities, rng.choice(R.MERCHANT_WORDS, n_merch), m_ids)],
        "mcc": rng.choice(R.MCC, n_merch),
        "country_code": weighted(rng, R.COUNTRIES, 0, 4, n_merch),
        "city": cities,
    }), out / "merchants.csv")

    # ---------- fx rates (EUR -> 19 currencies, every day of the year) ----------
    days = np.datetime64(f"{config.YEAR}-01-01") + np.arange(365).astype("timedelta64[D]")
    fx = []
    for code, _, _, base, _ in R.CURRENCIES:
        if code == "EUR":
            continue
        walk = base * np.exp(np.cumsum(rng.normal(0, 0.004, 365)))
        fx.append(pd.DataFrame({"base_currency": "EUR", "quote_currency": code,
                                "rate_date": days, "rate": np.round(walk, 8)}))
    write(pd.concat(fx), out / "fx_rates.csv")

    # ---------- transactions, ledger, alerts (chunked) ----------
    cur_codes = [r[0] for r in R.CURRENCIES]
    cur_w = np.array([r[4] for r in R.CURRENCIES], float)
    rates = np.array([eur_rate[x] for x in cur_codes])
    alert_id = 0
    for start in range(1, n_tx + 1, CHUNK):
        end = min(start + CHUNK, n_tx + 1)
        n = end - start
        tx_ids = np.arange(start, end)
        account = rng.integers(1, n_acc + 1, n)
        channel = pick(rng, R.CHANNELS, n)
        use_extra = (rng.random(n) < 0.2) & (extra_card[account] > 0)
        card = pd.array(np.where(use_extra, extra_card[account], account), dtype="Int64")
        card[channel != "CARD"] = pd.NA
        merchant = pd.array(rng.integers(1, n_merch + 1, n), dtype="Int64")
        merchant[channel == "TRANSFER"] = pd.NA
        ci = rng.choice(len(cur_codes), n, p=cur_w / cur_w.sum())
        amount_eur = rng.lognormal(3.5, 1.2, n)
        amount = np.round(amount_eur * rates[ci], 2)
        created = YEAR_START + rng.integers(0, YEAR_SECONDS, n).astype("timedelta64[s]")
        fee = np.where(channel == "TRANSFER", 0.0, np.round(amount * 0.005, 2))
        write(pd.DataFrame({
            "transaction_id": tx_ids, "account_id": account, "card_id": card, "merchant_id": merchant,
            "channel": channel, "amount": amount, "currency_code": np.array(cur_codes)[ci],
            "amount_base": np.round(amount_eur, 2), "fee": fee,
            "status": pick(rng, R.TX_STATUSES, n), "created_at": created,
        }), out / "transactions.csv", header=start == 1, mode="w" if start == 1 else "a")

        # two ledger entries per transaction: ids 2*tx-1 (principal), 2*tx (fee)
        booked = created + rng.integers(0, 3600, n).astype("timedelta64[s]")
        ledger = pd.DataFrame({
            "entry_id": np.column_stack([2 * tx_ids - 1, 2 * tx_ids]).ravel(),
            "transaction_id": np.repeat(tx_ids, 2),
            "account_id": np.repeat(account, 2),
            "direction": "D",
            "entry_type": np.tile(["PRINCIPAL", "FEE"], n),
            "amount": np.column_stack([amount, fee]).ravel(),
            "booked_at": np.repeat(booked, 2),
        })
        write(ledger, out / "ledger_entries.csv", header=start == 1, mode="w" if start == 1 else "a")

        mask = rng.random(n) < 0.02
        k = int(mask.sum())
        write(pd.DataFrame({
            "alert_id": np.arange(alert_id + 1, alert_id + k + 1),
            "transaction_id": tx_ids[mask],
            "rule_code": rng.choice(R.FRAUD_RULES, k),
            "score": np.round(rng.beta(2, 4, k), 3),
            "status": pick(rng, R.ALERT_STATUSES, k),
            "created_at": created[mask] + rng.integers(0, 600, k).astype("timedelta64[s]"),
        }), out / "fraud_alerts.csv", header=start == 1, mode="w" if start == 1 else "a")
        alert_id += k
        print(f"  transactions {end - 1:,}/{n_tx:,}")

    c["fraud_alerts"] = alert_id
    c["fx_rates"] = 19 * 365
    (out / "meta.json").write_text(json.dumps({"size": size, "seed": config.SEED, "counts": c}, indent=2))
    print(f"Generated {size} in {time.time() - t0:.1f}s -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", choices=config.SIZES, default="XS")
    generate(ap.parse_args().size)
