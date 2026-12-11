"""Central configuration: dataset sizes, paths, connection settings."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ZTB_DATA", ROOT / "data"))
RESULTS_DIR = Path(os.environ.get("ZTB_RESULTS", ROOT / "results"))
MODEL_DIR = ROOT / "data_model"

SEED = 42

# Dataset size = number of rows in `transactions`. XS is a smoke test only.
SIZES = {
    "XS": 10_000,
    "S": 500_000,
    "M": 1_000_000,
    "L": 10_000_000,
}

ENGINES = ["postgres", "mysql", "cassandra", "mongo"]

# Benchmark: 1 discarded warm-up + 3 measured runs (+1 param set for EXPLAIN) per phase.
WARMUP_RUNS = 1
MEASURED_RUNS = 3
PHASES = ["A_no_index", "B_index"]

YEAR = 2025  # all generated activity happens in this year

PG = dict(host="localhost", port=int(os.environ.get("ZTB_PG_PORT", 5433)),
          user="ztb", password="ztb", dbname="fintech")
MYSQL = dict(host="127.0.0.1", port=int(os.environ.get("ZTB_MYSQL_PORT", 3307)),
             user="ztb", password="ztb", database="fintech")
CASSANDRA = dict(hosts=["127.0.0.1"], port=int(os.environ.get("ZTB_CASSANDRA_PORT", 9042)),
                 keyspace="fintech")
MONGO = dict(uri=os.environ.get("ZTB_MONGO_URI", "mongodb://localhost:27017"), db="fintech")


def counts(size: str) -> dict:
    """Row counts of every table derived from the transaction count."""
    n_tx = SIZES[size]
    n_cust = max(n_tx // 20, 100)
    n_acc = int(n_cust * 1.3)
    return {
        "transactions": n_tx,
        "customers": n_cust,
        "kyc_verifications": int(n_cust * 1.2),
        "accounts": n_acc,
        "cards": int(n_acc * 1.2),
        "merchants": min(10_000, max(200, n_tx // 50)),
        "ledger_entries": 2 * n_tx,
        "fraud_alerts": n_tx // 50,  # 2 %
    }


def data_path(size: str) -> Path:
    p = DATA_DIR / size
    p.mkdir(parents=True, exist_ok=True)
    return p
