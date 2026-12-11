"""Connections, schema creation and index (re)building for the 4 engines."""
import re
import time

from . import config

RELATIONAL_TABLES = ["countries", "currencies", "customers", "kyc_verifications", "accounts", "cards",
                     "merchants", "fx_rates", "transactions", "ledger_entries", "fraud_alerts"]


def sql_statements(path):
    """Split a .sql/.cql file into statements (comments removed)."""
    text = "\n".join(line.split("--", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())
    return [s.strip() for s in text.split(";") if s.strip()]


def index_names(path):
    return re.findall(r"CREATE INDEX (?:IF NOT EXISTS )?(\w+)\s+ON\s+(\w+)", path.read_text(encoding="utf-8"))


def wait_for(fn, what, timeout=300):
    t0 = time.time()
    while True:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - engine not ready yet
            if time.time() - t0 > timeout:
                raise RuntimeError(f"{what} not reachable: {e}") from e
            time.sleep(3)


# ---------------------------------------------------------------- PostgreSQL
def pg_connect():
    import psycopg
    return wait_for(lambda: psycopg.connect(**config.PG, autocommit=False), "PostgreSQL")


def pg_create_schema(conn):
    with conn.cursor() as cur:
        cur.execute((config.MODEL_DIR / "postgresql.sql").read_text(encoding="utf-8"))
    conn.commit()


def pg_create_indexes(conn):
    conn.autocommit = True
    with conn.cursor() as cur:
        for stmt in sql_statements(config.MODEL_DIR / "postgresql_indexes.sql"):
            cur.execute(stmt)
    conn.autocommit = False


def pg_drop_indexes(conn):
    conn.autocommit = True
    with conn.cursor() as cur:
        for name, _ in index_names(config.MODEL_DIR / "postgresql_indexes.sql"):
            cur.execute(f"DROP INDEX IF EXISTS {name}")
        cur.execute("ANALYZE")
    conn.autocommit = False


# ---------------------------------------------------------------- MySQL
def mysql_connect():
    import mysql.connector
    return wait_for(lambda: mysql.connector.connect(**config.MYSQL, allow_local_infile=True,
                                                    autocommit=False), "MySQL")


def mysql_create_schema(conn):
    cur = conn.cursor()
    for stmt in sql_statements(config.MODEL_DIR / "mysql.sql"):
        cur.execute(stmt)
    conn.commit()


def mysql_create_indexes(conn):
    cur = conn.cursor()
    for stmt in sql_statements(config.MODEL_DIR / "mysql_indexes.sql"):
        cur.execute(stmt)
        if cur.with_rows:
            cur.fetchall()
    conn.commit()


def mysql_drop_indexes(conn):
    cur = conn.cursor()
    for name, table in index_names(config.MODEL_DIR / "mysql_indexes.sql"):
        cur.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema = DATABASE() "
                    "AND table_name = %s AND index_name = %s", (table, name))
        if cur.fetchone()[0]:
            try:
                cur.execute(f"DROP INDEX {name} ON {table}")
            except Exception as e:  # noqa: BLE001 - InnoDB reused it for a FK (error 1553): keep it
                print(f"  cannot drop {name}: {e}")
    cur.execute("ANALYZE TABLE " + ", ".join(RELATIONAL_TABLES))
    cur.fetchall()
    conn.commit()


# ---------------------------------------------------------------- Cassandra
def cassandra_connect(keyspace=True):
    from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
    from cassandra.policies import RoundRobinPolicy
    profile = ExecutionProfile(request_timeout=600, load_balancing_policy=RoundRobinPolicy())

    # The default asyncore reactor adds ~13 ms per request on Windows (timer tick); asyncio does not.
    from cassandra.io.asyncioreactor import AsyncioConnection

    def connect():
        cluster = Cluster(config.CASSANDRA["hosts"], port=config.CASSANDRA["port"],
                          execution_profiles={EXEC_PROFILE_DEFAULT: profile}, protocol_version=5,
                          connection_class=AsyncioConnection)
        return cluster.connect(config.CASSANDRA["keyspace"] if keyspace else None)
    return wait_for(connect, "Cassandra", timeout=600)


def cassandra_create_schema():
    s = cassandra_connect(keyspace=False)
    s.execute("DROP KEYSPACE IF EXISTS fintech")
    for stmt in sql_statements(config.MODEL_DIR / "cassandra.cql"):
        s.execute(stmt)
    s.cluster.shutdown()


def cassandra_create_indexes(session):
    for stmt in sql_statements(config.MODEL_DIR / "cassandra_indexes.cql"):
        session.execute(stmt)
    # wait until SAI indexes are built
    for name, _ in index_names(config.MODEL_DIR / "cassandra_indexes.cql"):
        for _ in range(3600):
            try:
                rows = list(session.execute(
                    "SELECT is_queryable, is_building FROM system_views.sai_column_indexes "
                    "WHERE keyspace_name = 'fintech' AND index_name = %s ALLOW FILTERING", (name,)))
            except Exception:  # noqa: BLE001 - view unavailable: fall back to a fixed wait
                time.sleep(10)
                break
            if rows and rows[0].is_queryable and not rows[0].is_building:
                break
            time.sleep(1)


def cassandra_drop_indexes(session):
    for name, _ in index_names(config.MODEL_DIR / "cassandra_indexes.cql"):
        session.execute(f"DROP INDEX IF EXISTS fintech.{name}")


# ---------------------------------------------------------------- MongoDB
MONGO_INDEXES = [
    ("transactions", [("account_id", 1), ("created_at", -1)], {}),
    ("transactions", [("status", 1), ("created_at", 1)], {}),
    ("transactions", [("merchant.country_code", 1), ("created_at", 1)], {}),
    ("transactions", [("customer.customer_id", 1)], {}),
    ("transactions", [("card.card_id", 1)], {}),
    ("customers", [("accounts.account_id", 1)], {}),
    ("customers", [("accounts.cards.card_id", 1)], {}),
    ("fraud_alerts", [("transaction_id", 1)], {}),
    ("fraud_alerts", [("created_at", 1)], {}),
    ("fraud_alerts", [("created_at", 1), ("score", -1)], {"partialFilterExpression": {"status": "OPEN"},
                                                          "name": "open_alerts_partial"}),
    ("fraud_alerts", [("rule_code", 1), ("status", 1), ("created_at", 1)], {}),
    ("fx_rates", [("rate_date", 1)], {}),
]


def mongo_connect():
    from pymongo import MongoClient

    def connect():
        client = MongoClient(config.MONGO["uri"], serverSelectionTimeoutMS=3000)
        client.admin.command("ping")
        return client[config.MONGO["db"]]
    return wait_for(connect, "MongoDB")


def mongo_create_indexes(db):
    for coll, keys, opts in MONGO_INDEXES:
        db[coll].create_index(keys, **opts)


def mongo_drop_indexes(db):
    for coll in ["transactions", "customers", "fraud_alerts", "fx_rates", "merchants"]:
        db[coll].drop_indexes()  # keeps the mandatory _id index
