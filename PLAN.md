# ZTB project: plan for a 4.0 grade

Topic: **Performance comparison of 2 relational and 2 non-relational DBMSs on a fintech payment-processing workload.**
Engines: PostgreSQL 17, MySQL 8.4, Apache Cassandra 5.0, MongoDB 8. How to run: `README.md`.

---

## 1. Requirements checklist (3.0 + 4.0)

| Req. | What the rules require | How we meet it |
|------|------------------------|----------------|
| 3.0-1 | Goal and scope | Report ch. 1 |
| 3.0-2/3 | DBMS description, pros/cons | Report ch. 2, one subchapter per engine |
| 3.0-4 | Fault tolerance, security, migrations, integrations, scalability (theory) | Report ch. 3, one comparison table plus a description per engine |
| 3.0-5 | Business use cases | Report ch. 4 (fintech, e-commerce, IoT, ...) |
| 3.0-6 / **4.0-3** | ≥5 / **≥10 tables in the relational system** | **11 tables, 3NF** (`data_model/postgresql.sql`) |
| 3.0-7 | Test application: requirements, technologies, how it works | Report ch. 6, Python benchmark app |
| 3.0-9 | 2 relational + 2 NoSQL | PG, MySQL, Cassandra, MongoDB |
| **4.0-1** | ≥2 different data models | Relational + wide-column (Cassandra) + document (MongoDB) |
| **4.0-2** | Use of indexes | `*_indexes.sql`, Cassandra SAI, MongoDB indexes; each index tied to a scenario |
| **4.0-4** | Query plan analysis | PG `EXPLAIN (ANALYZE, BUFFERS)`, MySQL `EXPLAIN ANALYZE`, Cassandra `TRACING ON`, Mongo profiler (`planSummary`, docs/keysExamined) |
| **4.0-5** | Results before and after indexes | Each scenario runs in 2 phases: baseline (PK only) → with indexes |
| **4.0-6** | Average of 3 runs per scenario | 3 measured runs (+1 warm-up run that is discarded), we also report min/max/std dev |
| **4.0-7** | Extended analysis and conclusions | Report ch. 8: scaling with data size, index cost on writes, cost of denormalization, plan analysis |
| **4.0-8** | ≥24 scenarios, ≥6 per CRUD operation | **24 scenarios: 6 C / 6 R / 6 U / 6 D** (section 5) |
| **4.0-9** | 3 data sizes (e.g. 500k / 1M / 10M) | **500k / 1M / 10M rows in `transactions`** (~31M rows in total at the large size) |
| 3.0-12 | Description + charts, report + presentation | Generated charts (matplotlib), report + slides |

Test matrix: 24 scenarios × 4 engines × 3 sizes × 2 index phases × 3 runs = **1,728 measurements**. This can only be done with automation. Doing it this way also covers one of the 5.0 items ("automating tests and result generation") if you want to go higher later.

---

## 2. Data model: what changed and why

Details in `data_model/README.md`. In short:
- The original **star schema + 7 staging tables** is a data warehouse design. It does not fit CRUD tests (no real UPDATE/DELETE on facts, SCD2), and the 7 `src_*` tables are loose staging tables, not a real 10-table relational model.
- **New version:** a normalized OLTP model with 11 related tables (countries, currencies, customers, kyc_verifications, accounts, cards, merchants, fx_rates, transactions, ledger_entries, fraud_alerts). The fintech domain stays the same.
- **NoSQL is modeled around queries** (Cassandra: one table per access pattern, denormalized rows; Mongo: embedded documents). The idea of denormalizing star-schema dimensions into the fact row is kept, applied where it belongs.

---

## 3. Environment and technologies

| Element | Choice |
|---------|--------|
| Infrastructure | Docker Compose: `postgres:17`, `mysql:8.4`, `cassandra:5.0`, `mongo:8.0`. Fixed memory limits per container so the comparison is fair |
| Language | Python 3.12 |
| Drivers | `psycopg` 3, `mysql-connector-python`, `cassandra-driver`, `pymongo` |
| Data generator | own NumPy generator with a fixed seed (seed 42) → CSV/Parquet. **The same data goes into all 4 engines** |
| Bulk load | PG `COPY`, MySQL `LOAD DATA INFILE`, Cassandra concurrent prepared inserts, Mongo `insert_many` |
| Timing | `time.perf_counter_ns()` around the operation, on the client side |
| Results | CSV (`engine, size, index_phase, scenario, run, ms`) → `pandas` → `matplotlib` charts |
| Repository | Git: `docker/`, `data_model/`, `generator/`, `benchmark/`, `results/`, `report/` |

Hardware: 10M transactions is ~31M relational rows and roughly 15–25 GB of data across all engines. Cassandra needs about 4 GB of heap. We need to agree which machine runs the final tests (always the same one).

---

## 4. Test method

1. For each size S/M/L: drop → create schema (baseline) → bulk load → `ANALYZE`/`nodetool flush`.
2. **Phase A (no indexes)**: for each scenario, 1 warm-up run + 3 measured runs.
3. Create indexes (`*_indexes.sql`, SAI, Mongo indexes), refresh statistics.
4. **Phase B (with indexes)**: the same scenarios, the same parameters.
5. For each scenario we record the query plan (EXPLAIN / TRACING / explain) in both phases.
6. Every run (warm-up, 3 measured runs, plan capture) gets its own parameter set: different IDs, days and customers. They are drawn so that runs never interfere (a row deleted in one run is not used anywhere else). Writes are really committed (no rollback), and the data is reloaded before every benchmark run.
7. Scenario parameters (IDs, dates) are drawn once with a fixed seed and are identical for all engines.

---

## 5. Test scenarios (24)

| ID | Operation | Description | What it shows |
|----|-----------|-------------|---------------|
| **C1** | INSERT | One new customer | Baseline insert cost |
| **C2** | INSERT | One transaction (FK checks in RDBMS; 3 table copies in Cassandra) | Cost of integrity vs cost of denormalization |
| **C3** | INSERT | Batch of 1,000 transactions | Batch throughput |
| **C4** | INSERT | Transaction + 2 ledger entries atomically (RDBMS transaction / Cassandra LOGGED BATCH / Mongo transaction) | Atomicity cost |
| **C5** | INSERT | Bulk 10,000 ledger entries | Bulk load |
| **C6** | INSERT | Fraud alert linked to a transaction | Insert with a relationship |
| **R1** | SELECT | Transaction by PK | Point lookup |
| **R2** | SELECT | Last 50 transactions of an account (ORDER BY date) | Composite index / clustering key |
| **R3** | SELECT | PENDING transactions from a given day | Filter on a non-key column (index vs full scan) |
| **R4** | SELECT | Full statement for an account for a month: tx + card + merchant + customer segment | **JOIN of 4 tables vs denormalized row** |
| **R5** | SELECT | Daily turnover (SUM amount_base) for merchants from one country over a month | Aggregation |
| **R6** | SELECT | Open fraud alerts with score > 0.8 from the last 7 days | Partial index / range on clustering key |
| **U1** | UPDATE | Change transaction status by PK | Point update |
| **U2** | UPDATE | Change account balance (balance = balance - x) | Read-modify-write; in Cassandra no atomic increment on decimal → discussion point |
| **U3** | UPDATE | PENDING → EXPIRED for transactions older than X | Bulk update by range; in Cassandra = delete + insert |
| **U4** | UPDATE | Block all cards of a customer | Update via relationship (customer → accounts → cards) |
| **U5** | UPDATE | Change customer segment | **1 row in RDBMS vs N denormalized copies in NoSQL** |
| **U6** | UPDATE | Close OPEN fraud alerts for a given rule_code from a given day | Update on a non-key column |
| **D1** | DELETE | Transaction by PK (+ cascade ledger, alerts) | Point delete + cascade |
| **D2** | DELETE | Fraud alerts from a given day (retention) | Delete by range |
| **D3** | DELETE | A customer's card (transactions.card_id → NULL) | ON DELETE SET NULL; needs an index on the FK |
| **D4** | DELETE | Customer with all data (accounts, cards, tx, ledger) | Deep cascade vs manual cleanup in NoSQL |
| **D5** | DELETE | FX rates for a given day | Delete by a non-key column |
| **D6** | DELETE | Batch of 1,000 transactions by ID list | Batch delete |

---

## 6. Report structure (Polish, as required)
1. Goal and scope of the work
2. Description of the chosen DBMSs + pros/cons
3. Fault tolerance, security, migrations, integrations, scalability
4. Business use cases
5. Data set description: domain, 11-table ERD, NoSQL models, sizes, generator
6. Test application: requirements, technologies, architecture, how it works
7. Test method + scenario list
8. Results: per CRUD × size × engine, before/after indexes; query plan analysis; **extended analysis**: scaling with size, index overhead on INSERT/UPDATE, normalization vs denormalization (R4 vs U5), anomalies
9. Conclusions
Plus a presentation of about 15 slides summarizing the same content.

---

## 7. Stages (to align with the class schedule)

| # | Stage | Output | Approx. effort |
|---|-------|--------|----------------|
| 1 | Topic approved by the lecturer (by the 2nd class at the latest), schedule, task split | Approved topic + schedule | — |
| 2 | Docker Compose with 4 engines, schemas (relational + NoSQL), indexes | `docker/`, `data_model/` | 1–2 days |
| 3 | Data generator (seed, 3 sizes, export to CSV) + loaders for 4 engines | `generator/`, load times (an extra result for the report) | 2–3 days |
| 4 | Benchmark app: 24 scenarios × 4 adapters, runner, CSV + EXPLAIN logging | `benchmark/` | 4–6 days |
| 5 | Theory part of the report (ch. 1–4), in parallel with 3–4 | Report draft | 3–4 days |
| 6 | Test runs S → M → L (L takes many hours; run overnight) | `results/*.csv`, plans | 2–3 days |
| 7 | Charts + results analysis + conclusions | ch. 8–9, charts | 2–3 days |
| 8 | Presentation + final report | PDF + slides | 1–2 days |

Suggested split for 2 people: **Person A**: PostgreSQL + MySQL (schemas, indexes, adapters, EXPLAIN analysis) + theory ch. 2–3 for the RDBMSs. **Person B**: Cassandra + MongoDB (models, adapters, plan analysis) + theory for NoSQL. **Together**: generator, runner, charts, conclusions.

---

## 8. Risks
- **10M on a laptop:** loading and running tests on L takes hours. Mitigation: bulk loaders, overnight runs, a script that can resume from the last finished scenario.
- **An unfair comparison** (different memory limits, cold cache in one engine and warm in another) → fixed container limits, warm-up run, the same machine.
- **MySQL automatically indexes FKs** → the baseline differs from PG; this has to be described.
