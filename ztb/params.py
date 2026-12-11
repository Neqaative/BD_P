"""Deterministic scenario parameters, identical for every engine.

Every scenario gets RUNS_PER_PHASE parameter sets per phase:
  [0] = EXPLAIN / plan capture, [1] = warm-up (discarded), [2..4] = measured runs.
All sets are disjoint where it matters (a row deleted by one run is never
read or modified by another), so runs never interfere with each other.
"""
from datetime import date, datetime, timedelta
from functools import lru_cache

import numpy as np

from . import config, refdata as R
from .load import read

RUNS_PER_PHASE = 1 + config.WARMUP_RUNS + config.MEASURED_RUNS   # 5
TOTAL = RUNS_PER_PHASE * len(config.PHASES)                     # 10
SCENARIOS = [f"{op}{i}" for op in "CRUD" for i in range(1, 7)]

NEW_ID_BASE = {"C2": 1_000_000_000, "C3": 2_000_000_000, "C4": 3_000_000_000,
               "C5": 4_000_000_000, "C6": 5_000_000_000}


@lru_cache(maxsize=None)
def build(size: str) -> dict:
    rng = np.random.default_rng(config.SEED + 1)
    acc = read(size, "accounts", usecols=["account_id", "customer_id"])
    cust = read(size, "customers", usecols=["customer_id", "segment", "country_code"]).set_index("customer_id")
    cards = read(size, "cards", usecols=["card_id", "account_id", "brand", "card_type"]).set_index("card_id")
    merch = read(size, "merchants", usecols=["merchant_id", "name", "mcc", "country_code"])
    tx = read(size, "transactions", usecols=["transaction_id", "account_id", "card_id", "created_at"])
    n_cust, n_acc = len(cust), len(acc)
    acc_owner = acc.set_index("account_id")["customer_id"]

    # customers reserved for U4 / U5 / D4, and everything owned by the D4 customers is off-limits elsewhere
    special = rng.choice(np.arange(1, n_cust + 1), 3 * TOTAL, replace=False)
    u4_c, u5_c, d4_c = special[:TOTAL], special[TOTAL:2 * TOTAL], special[2 * TOTAL:]
    banned_acc = set(acc[acc.customer_id.isin(set(special))].account_id)
    tx_ok = tx[~tx.account_id.isin(banned_acc)]
    acc_ok = np.array(sorted(set(acc.account_id) - banned_acc))

    d6_batch = min(1000, len(tx_ok) // 100)
    tx_pick = rng.choice(tx_ok.transaction_id.values, 4 * TOTAL + TOTAL * d6_batch, replace=False)
    r1_tx, u1_tx, d1_tx, c6_tx = (tx_pick[i * TOTAL:(i + 1) * TOTAL] for i in range(4))
    d6_tx = tx_pick[4 * TOTAL:].reshape(TOTAL, d6_batch)
    deleted = set(d1_tx) | set(d6_tx.ravel())
    readable = tx_ok[~tx_ok.transaction_id.isin(deleted)]

    days = [date(config.YEAR, 1, 1) + timedelta(int(d)) for d in rng.choice(358, 5 * TOTAL, replace=False)]
    r3_d, u3_d, u6_d, d2_d, d5_d = (days[i * TOTAL:(i + 1) * TOTAL] for i in range(5))

    # D3: extra cards (not the primary card) that were used in transactions
    used_extra = tx_ok[tx_ok.card_id.notna() & (tx_ok.card_id > n_acc)].card_id.unique()
    d3_cards = rng.choice(used_extra, TOTAL, replace=False) if len(used_extra) >= TOTAL else \
        rng.choice(np.arange(n_acc + 1, len(cards) + 1), TOTAL, replace=False)

    def dt(d: date):
        return datetime(d.year, d.month, d.day)

    def rand_ts():
        return datetime(config.YEAR, 1, 1) + timedelta(seconds=int(rng.integers(0, 365 * 86_400)))

    def new_tx(tx_id, account_id):
        account_id = int(account_id)
        cid = int(acc_owner[account_id])
        card = cards.loc[account_id]  # primary card has the same id as its account
        m = merch.iloc[int(rng.integers(0, len(merch)))]
        amount = round(float(rng.lognormal(3.5, 1.0)), 2)
        return {"transaction_id": int(tx_id), "account_id": account_id, "customer_id": cid,
                "customer_segment": cust.at[cid, "segment"], "customer_country": cust.at[cid, "country_code"],
                "card_id": account_id, "card_brand": card.brand, "card_type": card.card_type,
                "merchant_id": int(m.merchant_id), "merchant_name": m["name"],
                "merchant_country": m.country_code, "merchant_mcc": m.mcc, "channel": "CARD",
                "amount": amount, "currency_code": "EUR", "amount_base": amount,
                "fee": round(amount * 0.005, 2), "status": "AUTHORIZED", "created_at": rand_ts()}

    def ledger(entry_id, tx_id, account_id, amount, kind="PRINCIPAL"):
        return {"entry_id": int(entry_id), "transaction_id": int(tx_id), "account_id": int(account_id),
                "direction": "D", "entry_type": kind, "amount": amount, "booked_at": rand_ts()}

    P = {s: [] for s in SCENARIOS}
    countries = [c[0] for c in R.COUNTRIES[:8]]
    readable_arr = readable[["transaction_id", "account_id", "created_at"]].values
    for k in range(TOTAL):
        # ---------- CREATE ----------
        P["C1"].append({"customer_id": n_cust + 1 + k, "first_name": "Test", "last_name": f"User{k}",
                        "email": f"new{k}@mail.example", "phone": "+48500000000", "birth_date": date(1990, 1, 1),
                        "country_code": "PL", "segment": "RETAIL", "created_at": rand_ts()})
        P["C2"].append(new_tx(NEW_ID_BASE["C2"] + k, rng.choice(acc_ok)))
        P["C3"].append({"rows": [new_tx(NEW_ID_BASE["C3"] + k * 1000 + i, rng.choice(acc_ok))
                                 for i in range(1000)]})
        t = new_tx(NEW_ID_BASE["C4"] + k, rng.choice(acc_ok))
        P["C4"].append({"tx": t, "ledger": [
            ledger(NEW_ID_BASE["C4"] + 2 * k, t["transaction_id"], t["account_id"], t["amount"]),
            ledger(NEW_ID_BASE["C4"] + 2 * k + 1, t["transaction_id"], t["account_id"], t["fee"], "FEE")]})
        src = readable_arr[rng.integers(0, len(readable_arr), 10_000)]
        P["C5"].append({"rows": [ledger(NEW_ID_BASE["C5"] + k * 10_000 + i, r[0], r[1],
                                        round(float(rng.uniform(1, 500)), 2), "INTERCHANGE")
                                 for i, r in enumerate(src)]})
        P["C6"].append({"alert_id": NEW_ID_BASE["C6"] + k, "transaction_id": int(c6_tx[k]),
                        "rule_code": "VELOCITY", "score": 0.97, "status": "OPEN", "created_at": rand_ts()})
        # ---------- READ ----------
        P["R1"].append({"transaction_id": int(r1_tx[k])})
        row = readable_arr[int(rng.integers(0, len(readable_arr)))]
        P["R2"].append({"account_id": int(row[1])})
        P["R3"].append({"status": "PENDING", "from": dt(r3_d[k]), "to": dt(r3_d[k]) + timedelta(days=1)})
        row = readable_arr[int(rng.integers(0, len(readable_arr)))]
        m_start = datetime(row[2].year, row[2].month, 1)
        m_end = datetime(m_start.year + (m_start.month == 12), m_start.month % 12 + 1, 1)
        P["R4"].append({"account_id": int(row[1]), "month": m_start.strftime("%Y-%m"),
                        "from": m_start, "to": m_end})
        month = int(rng.integers(1, 13))
        f = datetime(config.YEAR, month, 1)
        t_ = datetime(config.YEAR + (month == 12), month % 12 + 1, 1)
        P["R5"].append({"country": countries[k % len(countries)], "from": f, "to": t_,
                        "days": [(f + timedelta(i)).date() for i in range((t_ - f).days)]})
        d0 = date(config.YEAR, 1, 1) + timedelta(int(rng.integers(0, 358)))
        P["R6"].append({"min_score": 0.8, "from": dt(d0), "to": dt(d0) + timedelta(days=7),
                        "days": [d0 + timedelta(i) for i in range(7)]})
        # ---------- UPDATE ----------
        P["U1"].append({"transaction_id": int(u1_tx[k]), "status": "REFUNDED"})
        a = int(rng.choice(acc_ok))
        P["U2"].append({"account_id": a, "customer_id": int(acc_owner[a]),
                        "delta": round(float(rng.uniform(1, 200)), 2)})
        P["U3"].append({"from": dt(u3_d[k]), "to": dt(u3_d[k]) + timedelta(days=1)})
        P["U4"].append({"customer_id": int(u4_c[k])})
        P["U5"].append({"customer_id": int(u5_c[k]), "segment": "PREMIUM"})
        P["U6"].append({"rule_code": R.FRAUD_RULES[k % len(R.FRAUD_RULES)], "day": u6_d[k],
                        "from": dt(u6_d[k]), "to": dt(u6_d[k]) + timedelta(days=1)})
        # ---------- DELETE ----------
        P["D1"].append({"transaction_id": int(d1_tx[k])})
        P["D2"].append({"day": d2_d[k], "from": dt(d2_d[k]), "to": dt(d2_d[k]) + timedelta(days=1)})
        card_id = int(d3_cards[k])
        P["D3"].append({"card_id": card_id, "account_id": int(cards.at[card_id, "account_id"])})
        P["D4"].append({"customer_id": int(d4_c[k])})
        P["D5"].append({"rate_date": d5_d[k], "rate_dt": dt(d5_d[k]),
                        "quotes": [c[0] for c in R.CURRENCIES if c[0] != "EUR"]})
        P["D6"].append({"ids": [int(x) for x in d6_tx[k]]})
    return P


def for_phase(size: str, scenario: str, phase_idx: int) -> list:
    return build(size)[scenario][phase_idx * RUNS_PER_PHASE:(phase_idx + 1) * RUNS_PER_PHASE]
