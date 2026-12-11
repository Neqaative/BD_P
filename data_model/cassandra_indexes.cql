-- =====================================================================
-- "WITH INDEXES" phase - Cassandra 5.0 Storage-Attached Indexes (SAI).
-- Without them, lookups on non-key columns of transactions_by_id need
-- ALLOW FILTERING = a full cluster scan (phase A). The queries stay the same.
-- =====================================================================
USE fintech;
CREATE INDEX IF NOT EXISTS tx_status_sai  ON transactions_by_id (status)     USING 'sai';  -- R3, U3
CREATE INDEX IF NOT EXISTS tx_created_sai ON transactions_by_id (created_at) USING 'sai';  -- R3, U3
CREATE INDEX IF NOT EXISTS tx_card_sai    ON transactions_by_id (card_id)    USING 'sai';  -- D3
CREATE INDEX IF NOT EXISTS fraud_rule_sai ON fraud_alerts_by_day (rule_code) USING 'sai';  -- U6
