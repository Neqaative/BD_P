"""24 CRUD scenarios for PostgreSQL and MySQL (identical SQL, %s placeholders).

Each scenario returns a list of steps executed in ONE transaction:
  (sql, args)            single statement
  (sql, [args, ...], "many")  executemany (batch)
"""
from .. import db

TX_COLS = ["transaction_id", "account_id", "card_id", "merchant_id", "channel", "amount", "currency_code",
           "amount_base", "fee", "status", "created_at"]
INS_TX = f"INSERT INTO transactions ({', '.join(TX_COLS)}) VALUES ({', '.join(['%s'] * len(TX_COLS))})"
LEDGER_COLS = ["entry_id", "transaction_id", "account_id", "direction", "entry_type", "amount", "booked_at"]
INS_LEDGER = (f"INSERT INTO ledger_entries ({', '.join(LEDGER_COLS)}) "
              f"VALUES ({', '.join(['%s'] * len(LEDGER_COLS))})")


def tx_args(t):
    return tuple(t[c] for c in TX_COLS)


def ledger_args(e):
    return tuple(e[c] for c in LEDGER_COLS)


def in_list(n):
    return ", ".join(["%s"] * n)


def steps(sid, p):
    if sid == "C1":
        return [("INSERT INTO customers (customer_id, first_name, last_name, email, phone, birth_date, "
                 "country_code, segment, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                 (p["customer_id"], p["first_name"], p["last_name"], p["email"], p["phone"], p["birth_date"],
                  p["country_code"], p["segment"], p["created_at"]))]
    if sid == "C2":
        return [(INS_TX, tx_args(p))]
    if sid == "C3":
        return [(INS_TX, [tx_args(t) for t in p["rows"]], "many")]
    if sid == "C4":
        return [(INS_TX, tx_args(p["tx"])), (INS_LEDGER, [ledger_args(e) for e in p["ledger"]], "many")]
    if sid == "C5":
        return [(INS_LEDGER, [ledger_args(e) for e in p["rows"]], "many")]
    if sid == "C6":
        return [("INSERT INTO fraud_alerts (alert_id, transaction_id, rule_code, score, status, created_at) "
                 "VALUES (%s,%s,%s,%s,%s,%s)",
                 (p["alert_id"], p["transaction_id"], p["rule_code"], p["score"], p["status"], p["created_at"]))]

    if sid == "R1":
        return [("SELECT * FROM transactions WHERE transaction_id = %s", (p["transaction_id"],))]
    if sid == "R2":
        return [("SELECT * FROM transactions WHERE account_id = %s ORDER BY created_at DESC LIMIT 50",
                 (p["account_id"],))]
    if sid == "R3":
        return [("SELECT * FROM transactions WHERE status = %s AND created_at >= %s AND created_at < %s",
                 (p["status"], p["from"], p["to"]))]
    if sid == "R4":
        return [("SELECT t.transaction_id, t.created_at, t.amount, t.currency_code, t.amount_base, t.status, "
                 "t.channel, c.brand, c.card_type, m.name, m.country_code, m.mcc, cu.segment, "
                 "cu.country_code AS customer_country "
                 "FROM transactions t "
                 "JOIN accounts a ON a.account_id = t.account_id "
                 "JOIN customers cu ON cu.customer_id = a.customer_id "
                 "LEFT JOIN cards c ON c.card_id = t.card_id "
                 "LEFT JOIN merchants m ON m.merchant_id = t.merchant_id "
                 "WHERE t.account_id = %s AND t.created_at >= %s AND t.created_at < %s "
                 "ORDER BY t.created_at DESC", (p["account_id"], p["from"], p["to"]))]
    if sid == "R5":
        return [("SELECT CAST(t.created_at AS DATE) AS day, SUM(t.amount_base) AS volume, COUNT(*) AS cnt "
                 "FROM transactions t JOIN merchants m ON m.merchant_id = t.merchant_id "
                 "WHERE m.country_code = %s AND t.created_at >= %s AND t.created_at < %s "
                 "GROUP BY CAST(t.created_at AS DATE) ORDER BY day", (p["country"], p["from"], p["to"]))]
    if sid == "R6":
        return [("SELECT * FROM fraud_alerts WHERE status = 'OPEN' AND score > %s "
                 "AND created_at >= %s AND created_at < %s ORDER BY score DESC",
                 (p["min_score"], p["from"], p["to"]))]

    if sid == "U1":
        return [("UPDATE transactions SET status = %s WHERE transaction_id = %s",
                 (p["status"], p["transaction_id"]))]
    if sid == "U2":
        return [("UPDATE accounts SET balance = balance - %s WHERE account_id = %s",
                 (p["delta"], p["account_id"]))]
    if sid == "U3":
        return [("UPDATE transactions SET status = 'EXPIRED' WHERE status = 'PENDING' "
                 "AND created_at >= %s AND created_at < %s", (p["from"], p["to"]))]
    if sid == "U4":
        return [("UPDATE cards SET status = 'BLOCKED' WHERE account_id IN "
                 "(SELECT account_id FROM accounts WHERE customer_id = %s)", (p["customer_id"],))]
    if sid == "U5":
        return [("UPDATE customers SET segment = %s WHERE customer_id = %s", (p["segment"], p["customer_id"]))]
    if sid == "U6":
        return [("UPDATE fraud_alerts SET status = 'DISMISSED' WHERE rule_code = %s AND status = 'OPEN' "
                 "AND created_at >= %s AND created_at < %s", (p["rule_code"], p["from"], p["to"]))]

    if sid == "D1":
        return [("DELETE FROM transactions WHERE transaction_id = %s", (p["transaction_id"],))]
    if sid == "D2":
        return [("DELETE FROM fraud_alerts WHERE created_at >= %s AND created_at < %s", (p["from"], p["to"]))]
    if sid == "D3":
        return [("DELETE FROM cards WHERE card_id = %s", (p["card_id"],))]
    if sid == "D4":
        return [("DELETE FROM customers WHERE customer_id = %s", (p["customer_id"],))]
    if sid == "D5":
        return [("DELETE FROM fx_rates WHERE rate_date = %s", (p["rate_date"],))]
    if sid == "D6":
        return [(f"DELETE FROM transactions WHERE transaction_id IN ({in_list(len(p['ids']))})",
                 tuple(p["ids"]))]
    raise KeyError(sid)


class Relational:
    def __init__(self, kind):
        self.kind = kind
        self.conn = db.pg_connect() if kind == "postgres" else db.mysql_connect()

    def cursor(self):
        return self.conn.cursor() if self.kind == "postgres" else self.conn.cursor(buffered=True)

    def run(self, sid, p):
        cur = self.cursor()
        n = 0
        try:
            for st in steps(sid, p):
                if len(st) == 3:
                    cur.executemany(st[0], st[1])
                else:
                    cur.execute(st[0], st[1])
                    if cur.description is not None:
                        n += len(cur.fetchall())
                n += max(cur.rowcount, 0) if cur.description is None else 0
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()
        return n

    def explain(self, sid, p):
        """Plan of every single-row/set statement, executed and rolled back."""
        out = []
        cur = self.cursor()
        try:
            for st in steps(sid, p):
                sql, args = st[0], (st[1][0] if len(st) == 3 else st[1])
                out.append(f"-- {sql}\n")
                if self.kind == "postgres":
                    cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, args)
                    out += [r[0] for r in cur.fetchall()]
                else:
                    for prefix in ("EXPLAIN ANALYZE ", "EXPLAIN FORMAT=TREE ", "EXPLAIN "):
                        try:
                            cur.execute(prefix + sql, args)
                            rows = cur.fetchall()
                            cols = [d[0] for d in cur.description]
                            out += [str(r[0]) if len(cols) == 1 else
                                    " | ".join(f"{c}={v}" for c, v in zip(cols, r)) for r in rows]
                            break
                        except Exception as e:  # noqa: BLE001 - try the next EXPLAIN form
                            self.conn.rollback()
                            last = e
                    else:
                        out.append(f"EXPLAIN not available: {last}")
                out.append("")
        finally:
            self.conn.rollback()
            cur.close()
        return "\n".join(out)

    def create_indexes(self):
        (db.pg_create_indexes if self.kind == "postgres" else db.mysql_create_indexes)(self.conn)

    def drop_indexes(self):
        (db.pg_drop_indexes if self.kind == "postgres" else db.mysql_drop_indexes)(self.conn)

    def close(self):
        self.conn.close()
