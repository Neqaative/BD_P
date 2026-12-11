-- =====================================================================
-- Fintech OLTP model - MySQL 8.4 (InnoDB, utf8mb4)
-- Same 11 tables and columns as postgresql.sql.
--
-- IMPORTANT for the before/after index comparison:
-- InnoDB automatically creates an index on every FOREIGN KEY column.
-- So the MySQL "baseline" already contains FK indexes (PostgreSQL's does not).
-- This must be stated in the report; the query-driven indexes from
-- mysql_indexes.sql are the ones compared before/after.
-- =====================================================================

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS fraud_alerts, ledger_entries, transactions, fx_rates,
                     cards, accounts, kyc_verifications, merchants, customers,
                     currencies, countries;
SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE countries (
    country_code  CHAR(2)      PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    region        VARCHAR(50)  NOT NULL,
    is_high_risk  BOOLEAN      NOT NULL DEFAULT FALSE
) ENGINE=InnoDB;

CREATE TABLE currencies (
    currency_code CHAR(3)      PRIMARY KEY,
    name          VARCHAR(50)  NOT NULL,
    minor_units   SMALLINT     NOT NULL DEFAULT 2
) ENGINE=InnoDB;

CREATE TABLE customers (
    customer_id   BIGINT       PRIMARY KEY,
    first_name    VARCHAR(60)  NOT NULL,
    last_name     VARCHAR(80)  NOT NULL,
    email         VARCHAR(120) NOT NULL UNIQUE,
    phone         VARCHAR(20),
    birth_date    DATE         NOT NULL,
    country_code  CHAR(2)      NOT NULL,
    segment       ENUM('RETAIL','PREMIUM','SME','CORPORATE') NOT NULL,
    created_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    CONSTRAINT fk_customers_country FOREIGN KEY (country_code) REFERENCES countries(country_code)
) ENGINE=InnoDB;

CREATE TABLE kyc_verifications (
    kyc_id          BIGINT      PRIMARY KEY,
    customer_id     BIGINT      NOT NULL,
    document_type   ENUM('ID_CARD','PASSPORT','DRIVING_LICENSE') NOT NULL,
    document_number VARCHAR(30) NOT NULL,
    status          ENUM('PENDING','VERIFIED','REJECTED','EXPIRED') NOT NULL,
    risk_level      ENUM('LOW','MEDIUM','HIGH') NOT NULL,
    submitted_at    DATETIME(3) NOT NULL,
    verified_at     DATETIME(3),
    CONSTRAINT fk_kyc_customer FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE accounts (
    account_id    BIGINT        PRIMARY KEY,
    customer_id   BIGINT        NOT NULL,
    iban          VARCHAR(34)   NOT NULL UNIQUE,
    currency_code CHAR(3)       NOT NULL,
    balance       DECIMAL(18,2) NOT NULL DEFAULT 0,
    credit_limit  DECIMAL(18,2) NOT NULL DEFAULT 0,
    status        ENUM('ACTIVE','BLOCKED','CLOSED') NOT NULL,
    opened_at     DATETIME(3)   NOT NULL,
    CONSTRAINT fk_accounts_customer FOREIGN KEY (customer_id)   REFERENCES customers(customer_id) ON DELETE CASCADE,
    CONSTRAINT fk_accounts_currency FOREIGN KEY (currency_code) REFERENCES currencies(currency_code)
) ENGINE=InnoDB;

CREATE TABLE cards (
    card_id       BIGINT      PRIMARY KEY,
    account_id    BIGINT      NOT NULL,
    pan_masked    CHAR(16)    NOT NULL,
    brand         ENUM('VISA','MASTERCARD','AMEX') NOT NULL,
    card_type     ENUM('DEBIT','CREDIT','VIRTUAL') NOT NULL,
    status        ENUM('ACTIVE','BLOCKED','EXPIRED') NOT NULL,
    expiry_date   DATE        NOT NULL,
    issued_at     DATETIME(3) NOT NULL,
    CONSTRAINT fk_cards_account FOREIGN KEY (account_id) REFERENCES accounts(account_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE merchants (
    merchant_id   BIGINT       PRIMARY KEY,
    name          VARCHAR(120) NOT NULL,
    mcc           CHAR(4)      NOT NULL,
    country_code  CHAR(2)      NOT NULL,
    city          VARCHAR(80)  NOT NULL,
    CONSTRAINT fk_merchants_country FOREIGN KEY (country_code) REFERENCES countries(country_code)
) ENGINE=InnoDB;

CREATE TABLE fx_rates (
    base_currency  CHAR(3)       NOT NULL,
    quote_currency CHAR(3)       NOT NULL,
    rate_date      DATE          NOT NULL,
    rate           DECIMAL(18,8) NOT NULL,
    PRIMARY KEY (base_currency, quote_currency, rate_date),
    CONSTRAINT fk_fx_base  FOREIGN KEY (base_currency)  REFERENCES currencies(currency_code),
    CONSTRAINT fk_fx_quote FOREIGN KEY (quote_currency) REFERENCES currencies(currency_code)
) ENGINE=InnoDB;

CREATE TABLE transactions (
    transaction_id BIGINT        PRIMARY KEY,
    account_id     BIGINT        NOT NULL,
    card_id        BIGINT,
    merchant_id    BIGINT,
    channel        ENUM('CARD','TRANSFER','BLIK') NOT NULL,
    amount         DECIMAL(18,2) NOT NULL,
    currency_code  CHAR(3)       NOT NULL,
    amount_base    DECIMAL(18,2) NOT NULL,
    fee            DECIMAL(12,2) NOT NULL DEFAULT 0,
    status         ENUM('PENDING','AUTHORIZED','SETTLED','DECLINED','REFUNDED','EXPIRED') NOT NULL,
    created_at     DATETIME(3)   NOT NULL,
    CONSTRAINT fk_tx_account  FOREIGN KEY (account_id)    REFERENCES accounts(account_id)   ON DELETE CASCADE,
    CONSTRAINT fk_tx_card     FOREIGN KEY (card_id)       REFERENCES cards(card_id)         ON DELETE SET NULL,
    CONSTRAINT fk_tx_merchant FOREIGN KEY (merchant_id)   REFERENCES merchants(merchant_id),
    CONSTRAINT fk_tx_currency FOREIGN KEY (currency_code) REFERENCES currencies(currency_code)
) ENGINE=InnoDB;

CREATE TABLE ledger_entries (
    entry_id       BIGINT        PRIMARY KEY,
    transaction_id BIGINT        NOT NULL,
    account_id     BIGINT        NOT NULL,
    direction      CHAR(1)       NOT NULL CHECK (direction IN ('D','C')),
    entry_type     ENUM('PRINCIPAL','FEE','INTERCHANGE','FX') NOT NULL,
    amount         DECIMAL(18,2) NOT NULL,
    booked_at      DATETIME(3)   NOT NULL,
    CONSTRAINT fk_ledger_tx      FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id) ON DELETE CASCADE,
    CONSTRAINT fk_ledger_account FOREIGN KEY (account_id)     REFERENCES accounts(account_id)         ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE fraud_alerts (
    alert_id       BIGINT       PRIMARY KEY,
    transaction_id BIGINT       NOT NULL,
    rule_code      VARCHAR(20)  NOT NULL,
    score          DECIMAL(4,3) NOT NULL CHECK (score BETWEEN 0 AND 1),
    status         ENUM('OPEN','INVESTIGATING','CONFIRMED','DISMISSED') NOT NULL,
    created_at     DATETIME(3)  NOT NULL,
    CONSTRAINT fk_fraud_tx FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id) ON DELETE CASCADE
) ENGINE=InnoDB;
