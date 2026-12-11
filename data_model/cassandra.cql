-- =====================================================================
-- Fintech model - Apache Cassandra 5.0 (wide-column, query-driven)
-- No JOINs, no FKs: tables are designed per access pattern and dimension
-- attributes are denormalized into the rows. Scenario ids: see PLAN.md s.5.
-- Secondary (SAI) indexes for the "with indexes" phase: cassandra_indexes.cql
-- =====================================================================

CREATE KEYSPACE IF NOT EXISTS fintech
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};
USE fintech;

-- ---------- entity tables ----------
CREATE TABLE IF NOT EXISTS customers (                    -- C1, U5, D4
    customer_id   bigint PRIMARY KEY,
    first_name    text, last_name text, email text, phone text,
    birth_date    date,
    country_code  text,
    segment       text,
    kyc_status    text,          -- latest KYC status copied here (no kyc table needed)
    kyc_risk      text,
    created_at    timestamp
);

CREATE TABLE IF NOT EXISTS accounts_by_customer (         -- U2, U4, U5, D4
    customer_id   bigint,
    account_id    bigint,
    iban          text,
    currency_code text,
    balance       decimal,
    credit_limit  decimal,
    status        text,
    opened_at     timestamp,
    PRIMARY KEY ((customer_id), account_id)
);

CREATE TABLE IF NOT EXISTS cards_by_account (             -- U4, D3, D4
    account_id    bigint,
    card_id       bigint,
    pan_masked    text, brand text, card_type text, status text,
    expiry_date   date,
    issued_at     timestamp,
    PRIMARY KEY ((account_id), card_id)
);

CREATE TABLE IF NOT EXISTS merchants (
    merchant_id   bigint PRIMARY KEY,
    name text, mcc text, country_code text, city text
);

CREATE TABLE IF NOT EXISTS fx_rates_by_pair (             -- D5
    base_currency  text,
    quote_currency text,
    rate_date      date,
    rate           decimal,
    PRIMARY KEY ((base_currency, quote_currency), rate_date)
) WITH CLUSTERING ORDER BY (rate_date DESC);

-- ---------- transactions: the same fact stored for three access paths ----------
CREATE TABLE IF NOT EXISTS transactions_by_id (           -- R1, R3, U1, U3, D1, D3, D6
    transaction_id   bigint PRIMARY KEY,
    account_id bigint, customer_id bigint, card_id bigint, merchant_id bigint,
    merchant_country text,
    channel text, amount decimal, currency_code text, amount_base decimal, fee decimal,
    status text, created_at timestamp
);

CREATE TABLE IF NOT EXISTS transactions_by_account_month ( -- R2, R4: the denormalized "star schema" row
    account_id       bigint,
    month            text,          -- 'YYYY-MM' bucket keeps partitions bounded
    created_at       timestamp,
    transaction_id   bigint,
    amount decimal, currency_code text, amount_base decimal, fee decimal, status text, channel text,
    card_id          bigint,
    card_type        text,          -- copied from cards
    card_brand       text,
    merchant_name    text,          -- copied from merchants
    merchant_country text,
    merchant_mcc     text,
    customer_segment text,          -- copied from customers (U5 must rewrite every copy)
    customer_country text,
    PRIMARY KEY ((account_id, month), created_at, transaction_id)
) WITH CLUSTERING ORDER BY (created_at DESC, transaction_id ASC);

CREATE TABLE IF NOT EXISTS volume_by_merchant_country_day ( -- R5: aggregation inside partitions
    merchant_country text,
    day              date,
    transaction_id   bigint,
    amount_base      decimal,
    PRIMARY KEY ((merchant_country, day), transaction_id)
);

-- ---------- ledger & fraud ----------
CREATE TABLE IF NOT EXISTS ledger_by_transaction (        -- C4, C5, D1
    transaction_id bigint,
    entry_id       bigint,
    account_id bigint, direction text, entry_type text, amount decimal, booked_at timestamp,
    PRIMARY KEY ((transaction_id), entry_id)
);

CREATE TABLE IF NOT EXISTS fraud_alerts_by_day (          -- C6, R6, U6, D2
    day            date,
    score          decimal,
    alert_id       bigint,
    transaction_id bigint, rule_code text, status text, created_at timestamp,
    PRIMARY KEY ((day), score, alert_id)
) WITH CLUSTERING ORDER BY (score DESC, alert_id ASC);
