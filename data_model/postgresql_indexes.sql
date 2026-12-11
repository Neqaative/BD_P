-- =====================================================================
-- "AFTER INDEXES" phase - PostgreSQL. Each index is tied to a test scenario
-- (see PLAN.md, section 5). Drop them all to return to the baseline.
-- =====================================================================

-- FK columns (PostgreSQL does NOT index FKs automatically)
CREATE INDEX ix_kyc_customer        ON kyc_verifications (customer_id);
CREATE INDEX ix_accounts_customer   ON accounts (customer_id);
CREATE INDEX ix_cards_account       ON cards (account_id);
CREATE INDEX ix_ledger_transaction  ON ledger_entries (transaction_id);
CREATE INDEX ix_ledger_account      ON ledger_entries (account_id, booked_at);
CREATE INDEX ix_fraud_transaction   ON fraud_alerts (transaction_id);

-- Query-driven indexes
CREATE INDEX ix_tx_account_created  ON transactions (account_id, created_at DESC);   -- R2, R4
CREATE INDEX ix_tx_status_created   ON transactions (status, created_at);           -- R3, U3
CREATE INDEX ix_tx_merchant         ON transactions (merchant_id);                  -- R5
CREATE INDEX ix_tx_card             ON transactions (card_id);                      -- D3 (ON DELETE SET NULL)
CREATE INDEX ix_tx_created_brin     ON transactions USING BRIN (created_at);        -- R5 range scans, B-Tree vs BRIN comparison
CREATE INDEX ix_fraud_score_open    ON fraud_alerts (created_at, score) WHERE status = 'OPEN';  -- R6 (partial index)
CREATE INDEX ix_fraud_rule_status   ON fraud_alerts (rule_code, status, created_at); -- U6
CREATE INDEX ix_fraud_created      ON fraud_alerts (created_at);                   -- D2
CREATE INDEX ix_fx_date             ON fx_rates (rate_date);                        -- D5

ANALYZE;
