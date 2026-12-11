# Data model: review of the original design and the corrected version

## 1. What was wrong with the original design (`architektura-star-schema-10-tabel-v2.pdf`)

| # | Problem | Why it matters for the grade |
|---|---------|------------------------------|
| 1 | **It is a data warehouse design (star schema + 7 staging tables), but the project measures CRUD.** In a star schema you do not UPDATE or DELETE facts, and SCD Type 2 turns every UPDATE of `dim_customers` into an INSERT of a new version. | 6 UPDATE and 6 DELETE scenarios (4.0, items 6 and 8) would be artificial and hard to defend. |
| 2 | **The 7 `src_*` tables are separate staging tables with no relationships between them.** The 10-table count comes from 3 star tables plus 7 loose source tables, and `src_raw_payments` duplicates `fact_transactions`. | The lecturer can reasonably say "this is 3 tables plus a staging area", not a 10-table relational model (4.0, item 3). |
| 3 | **It forces the same 10 tables onto Cassandra and DynamoDB.** The PDF itself calls this an anti-pattern, and the DynamoDB section contradicts itself ("Single-Table" but 10 tables fed by Streams). | The 10-table requirement applies only to the relational system. NoSQL should be modeled around queries, which is also the strongest argument for "two different data models" (4.0, item 1). |
| 4 | **The ETL layer (Streams, materialized views, Event Scheduler) is extra work that is never measured.** | It takes a lot of effort and adds nothing to any grading point. |
| 5 | **The star schema has no date dimension and no merchant dimension.** It is a weak star even on its own terms. | Fixed by the new model (merchants table; dates as columns). |
| 6 | **Partitioning `fact_transactions` in PostgreSQL breaks simple FKs** (the PK must include the partition key) and differs between engines. | It makes the before/after index comparison unfair. Dropped. It can come back later as an extra experiment. |

The fintech domain and its concepts (customers, KYC, accounts, cards, payments, ledger, FX, fraud/AML) were good and are **kept**. Only the structure changes.

## 2. Corrected relational model (PostgreSQL + MySQL): 11 tables, 3NF

```mermaid
erDiagram
    countries ||--o{ customers : "resides in"
    countries ||--o{ merchants : "located in"
    currencies ||--o{ accounts : "denominated in"
    currencies ||--o{ transactions : "paid in"
    currencies ||--o{ fx_rates : "base / quote"
    customers ||--o{ kyc_verifications : "verified by"
    customers ||--o{ accounts : owns
    accounts ||--o{ cards : "issues"
    accounts ||--o{ transactions : "debited"
    cards |o--o{ transactions : "used in"
    merchants |o--o{ transactions : "receives"
    transactions ||--|{ ledger_entries : "booked as"
    accounts ||--o{ ledger_entries : "posted to"
    transactions ||--o{ fraud_alerts : "flagged by"
```

| Table | Replaces from the PDF | Rows per dataset size (S / M / L) |
|-------|-----------------------|----------------------------|
| countries | (new dictionary) | ~60 |
| currencies | (new dictionary) | ~20 |
| customers | dim_customers + src_users_kyc | 25k / 50k / 500k |
| kyc_verifications | src_users_kyc | ~30k / 60k / 600k |
| accounts | src_accounts | ~33k / 65k / 650k |
| cards | src_cards + dim_instruments | ~40k / 80k / 800k |
| merchants | (new; missing dimension) | 10k |
| fx_rates | src_fx_rates | ~7k (19 pairs × 365 days) |
| **transactions** | fact_transactions + src_raw_payments | **500k / 1M / 10M** |
| ledger_entries | src_ledger_entries | 2× transactions |
| fraud_alerts | src_fraud_alerts | ~2% of transactions |

**Dataset size is defined as the row count of `transactions`.** The other tables scale with it, so the large set is about 31M rows in total.

Files: `postgresql.sql`, `mysql.sql` (tables + PK/UNIQUE = **baseline**), `postgresql_indexes.sql`, `mysql_indexes.sql` (**with indexes**).
Note: InnoDB indexes FK columns automatically. The MySQL baseline therefore already has FK indexes, and the report has to say so.

## 3. Cassandra: wide-column, query-driven (`cassandra.cql`, `cassandra_indexes.cql`)

10 tables designed around queries. `transactions_by_account_month` is the denormalized star-schema row: customer segment/country, card type and merchant are copied into every transaction. This keeps the PDF's original idea, applied to the engine where it belongs. One transaction is stored in 3 tables (`_by_id`, `_by_account_month`, `volume_by_merchant_country_day`), so every write, update and delete has to touch all copies. There is no cascade and no JOIN.

Before/after indexes: queries on non-key columns of `transactions_by_id` (status, created_at, card_id) and `fraud_alerts_by_day.rule_code` use `ALLOW FILTERING`, which is a full scan, in phase A. In phase B they use **SAI** (Storage-Attached Index). The query text is the same in both phases.

## 4. MongoDB: document model (`mongodb.js`). **Chosen instead of DynamoDB**

| Collection | Document | Why |
|------------|----------|-----|
| `customers` | customer + `kyc[]` + `accounts[]` (each with `cards[]`) | a customer's profile is read and written as a whole |
| `transactions` | transaction + snapshot `customer{}`, `card{}`, `merchant{}` + `ledger[]` | R4 without a JOIN; the ledger is always written with the transaction (C4 = a single atomic insert) |
| `fraud_alerts` | flat | many alerts per day, processed independently |
| `merchants`, `fx_rates` | flat | dictionaries |

Phase A: only `_id`. Phase B: 12 indexes (compound, multikey on `accounts.account_id`, partial for open alerts). Plans come from the profiler (`planSummary` COLLSCAN vs IXSCAN, `docsExamined`, `keysExamined`).

Why not DynamoDB: no EXPLAIN, DynamoDB Local gives unrealistic timings, and real AWS costs money.

Data models in the project: **relational** (PostgreSQL, MySQL), **wide-column** (Cassandra), **document** (MongoDB).
