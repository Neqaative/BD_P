-- =====================================================================
-- Fintech OLTP model - PostgreSQL 17
-- 11 tables, 3NF, full referential integrity.
-- Only PRIMARY KEY / UNIQUE constraints here = "BEFORE INDEXES" baseline.
-- Secondary indexes live in postgresql_indexes.sql ("AFTER INDEXES").
-- =====================================================================

DROP TABLE IF EXISTS fraud_alerts, ledger_entries, transactions, fx_rates,
                     cards, accounts, kyc_verifications, merchants, customers,
                     currencies, countries CASCADE;

-- ---------- dictionaries ----------
CREATE TABLE countries (
    country_code  CHAR(2)      PRIMARY KEY,            -- ISO 3166-1 alpha-2
    name          VARCHAR(100) NOT NULL,
    region        VARCHAR(50)  NOT NULL,               -- EU, UK, NA, APAC...
    is_high_risk  BOOLEAN      NOT NULL DEFAULT FALSE  -- AML high-risk jurisdiction
);

CREATE TABLE currencies (
    currency_code CHAR(3)      PRIMARY KEY,            -- ISO 4217
    name          VARCHAR(50)  NOT NULL,
    minor_units   SMALLINT     NOT NULL DEFAULT 2
);

-- ---------- customers & identity ----------
CREATE TABLE customers (
    customer_id   BIGINT       PRIMARY KEY,
    first_name    VARCHAR(60)  NOT NULL,
    last_name     VARCHAR(80)  NOT NULL,
    email         VARCHAR(120) NOT NULL UNIQUE,
    phone         VARCHAR(20),
    birth_date    DATE         NOT NULL,
    country_code  CHAR(2)      NOT NULL REFERENCES countries(country_code),
    segment       VARCHAR(20)  NOT NULL CHECK (segment IN ('RETAIL','PREMIUM','SME','CORPORATE')),
    created_at    TIMESTAMP    NOT NULL DEFAULT now()
);

CREATE TABLE kyc_verifications (
    kyc_id          BIGINT      PRIMARY KEY,
    customer_id     BIGINT      NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    document_type   VARCHAR(20) NOT NULL CHECK (document_type IN ('ID_CARD','PASSPORT','DRIVING_LICENSE')),
    document_number VARCHAR(30) NOT NULL,
    status          VARCHAR(20) NOT NULL CHECK (status IN ('PENDING','VERIFIED','REJECTED','EXPIRED')),
    risk_level      VARCHAR(10) NOT NULL CHECK (risk_level IN ('LOW','MEDIUM','HIGH')),
    submitted_at    TIMESTAMP   NOT NULL,
    verified_at     TIMESTAMP
);

-- ---------- payment instruments ----------
CREATE TABLE accounts (
    account_id    BIGINT        PRIMARY KEY,
    customer_id   BIGINT        NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    iban          VARCHAR(34)   NOT NULL UNIQUE,
    currency_code CHAR(3)       NOT NULL REFERENCES currencies(currency_code),
    balance       NUMERIC(18,2) NOT NULL DEFAULT 0,
    credit_limit  NUMERIC(18,2) NOT NULL DEFAULT 0,
    status        VARCHAR(10)   NOT NULL CHECK (status IN ('ACTIVE','BLOCKED','CLOSED')),
    opened_at     TIMESTAMP     NOT NULL
);

CREATE TABLE cards (
    card_id       BIGINT      PRIMARY KEY,
    account_id    BIGINT      NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    pan_masked    CHAR(16)    NOT NULL,                -- e.g. 411111******1234
    brand         VARCHAR(12) NOT NULL CHECK (brand IN ('VISA','MASTERCARD','AMEX')),
    card_type     VARCHAR(10) NOT NULL CHECK (card_type IN ('DEBIT','CREDIT','VIRTUAL')),
    status        VARCHAR(10) NOT NULL CHECK (status IN ('ACTIVE','BLOCKED','EXPIRED')),
    expiry_date   DATE        NOT NULL,
    issued_at     TIMESTAMP   NOT NULL
);

CREATE TABLE merchants (
    merchant_id   BIGINT       PRIMARY KEY,
    name          VARCHAR(120) NOT NULL,
    mcc           CHAR(4)      NOT NULL,               -- Merchant Category Code
    country_code  CHAR(2)      NOT NULL REFERENCES countries(country_code),
    city          VARCHAR(80)  NOT NULL
);

-- ---------- money movement ----------
CREATE TABLE fx_rates (
    base_currency  CHAR(3)       NOT NULL REFERENCES currencies(currency_code),
    quote_currency CHAR(3)       NOT NULL REFERENCES currencies(currency_code),
    rate_date      DATE          NOT NULL,
    rate           NUMERIC(18,8) NOT NULL,
    PRIMARY KEY (base_currency, quote_currency, rate_date)
);

CREATE TABLE transactions (
    transaction_id BIGINT        PRIMARY KEY,
    account_id     BIGINT        NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    card_id        BIGINT                 REFERENCES cards(card_id)       ON DELETE SET NULL, -- NULL for transfer/BLIK
    merchant_id    BIGINT                 REFERENCES merchants(merchant_id),                   -- NULL for P2P transfer
    channel        VARCHAR(10)   NOT NULL CHECK (channel IN ('CARD','TRANSFER','BLIK')),
    amount         NUMERIC(18,2) NOT NULL,
    currency_code  CHAR(3)       NOT NULL REFERENCES currencies(currency_code),
    amount_base    NUMERIC(18,2) NOT NULL,             -- converted to EUR using fx_rates
    fee            NUMERIC(12,2) NOT NULL DEFAULT 0,
    status         VARCHAR(12)   NOT NULL CHECK (status IN ('PENDING','AUTHORIZED','SETTLED','DECLINED','REFUNDED','EXPIRED')),
    created_at     TIMESTAMP     NOT NULL
);

CREATE TABLE ledger_entries (
    entry_id       BIGINT        PRIMARY KEY,
    transaction_id BIGINT        NOT NULL REFERENCES transactions(transaction_id) ON DELETE CASCADE,
    account_id     BIGINT        NOT NULL REFERENCES accounts(account_id)         ON DELETE CASCADE,
    direction      CHAR(1)       NOT NULL CHECK (direction IN ('D','C')),
    entry_type     VARCHAR(15)   NOT NULL CHECK (entry_type IN ('PRINCIPAL','FEE','INTERCHANGE','FX')),
    amount         NUMERIC(18,2) NOT NULL,
    booked_at      TIMESTAMP     NOT NULL
);

CREATE TABLE fraud_alerts (
    alert_id       BIGINT       PRIMARY KEY,
    transaction_id BIGINT       NOT NULL REFERENCES transactions(transaction_id) ON DELETE CASCADE,
    rule_code      VARCHAR(20)  NOT NULL,              -- VELOCITY, GEO_MISMATCH, AML_THRESHOLD, ML_SCORE...
    score          NUMERIC(4,3) NOT NULL CHECK (score BETWEEN 0 AND 1),
    status         VARCHAR(15)  NOT NULL CHECK (status IN ('OPEN','INVESTIGATING','CONFIRMED','DISMISSED')),
    created_at     TIMESTAMP    NOT NULL
);
