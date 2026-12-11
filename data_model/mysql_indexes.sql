-- =====================================================================
-- "AFTER INDEXES" phase - MySQL 8.4.
-- FK columns are already indexed by InnoDB, so only query-driven
-- (composite) indexes are added here. No BRIN / partial indexes in MySQL:
-- the composite equivalents are used, which is itself a comparison point.
-- =====================================================================

CREATE INDEX ix_tx_account_created ON transactions (account_id, created_at DESC);  -- R2, R4
CREATE INDEX ix_tx_status_created  ON transactions (status, created_at);          -- R3, U3
CREATE INDEX ix_tx_created         ON transactions (created_at);                  -- R5
CREATE INDEX ix_ledger_account     ON ledger_entries (account_id, booked_at);
CREATE INDEX ix_fraud_status_score ON fraud_alerts (status, created_at, score);   -- R6 (no partial index in MySQL)
CREATE INDEX ix_fraud_rule_status  ON fraud_alerts (rule_code, status, created_at); -- U6
CREATE INDEX ix_fraud_created      ON fraud_alerts (created_at);                    -- D2
CREATE INDEX ix_fx_date            ON fx_rates (rate_date);                      -- D5

ANALYZE TABLE transactions, ledger_entries, fraud_alerts, fx_rates;
