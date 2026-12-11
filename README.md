# ZTB – PostgreSQL vs MySQL vs Cassandra vs MongoDB (fintech CRUD benchmark)

Plan and requirements mapping: `PLAN.md` · Data model: `data_model/README.md`

## Requirements
- Docker with Compose v2 (Rancher Desktop with the *moby* engine, or Docker Desktop)
- Python 3.11

```powershell
py -3.11 -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
```

## Quick start (XS = 10,000 transactions, smoke test)
```powershell
venv\Scripts\python -m ztb.run_all --sizes XS
```
For each engine this starts its container, loads the data, runs 24 scenarios × 2 phases × (1 warm-up + 3 runs), saves the query plans and stops the container. At the end it generates charts.

## Step by step
```powershell
venv\Scripts\python -m ztb.generate --size XS            # CSVs -> data\XS
docker compose --profile postgres up -d --wait postgres
venv\Scripts\python -m ztb.load  --engine postgres --size XS
venv\Scripts\python -m ztb.bench --engine postgres --size XS   # --only R1 R4 for a subset of scenarios
docker compose --profile postgres stop postgres
venv\Scripts\python -m ztb.charts
```
Engines: `postgres`, `mysql`, `cassandra`, `mongo`. Sizes: `XS` (10k), `S` (500k), `M` (1M), `L` (10M transactions).
**Scenarios modify the data, so reload (`ztb.load`) before every repeated `ztb.bench`.**
For S/M/L you can move the data elsewhere, e.g. `$env:ZTB_DATA="D:\ztb\data"`.

## Outputs (`results/`)
| File | Contents |
|------|----------|
| `raw_<engine>_<size>.csv` | every measurement (phase, scenario, run, ms, rows, error) |
| `summary.csv` / `summary.md` | mean, std dev, min, max of 3 runs + speed-up from indexes (A/B) |
| `plans/<engine>_<size>/<phase>_<scenario>.txt` | EXPLAIN ANALYZE (PG/MySQL), TRACING (Cassandra), profiler (Mongo) |
| `charts/*.png` | charts by CRUD operation, before/after indexes, scaling with size |
| `load_times.csv` | load time for each engine and size |

## Layout
```
docker-compose.yml     4 engines, one profile each, equal limits (4 GB RAM, 2 CPU)
data_model/            DDL: postgresql.sql, mysql.sql, cassandra.cql, mongodb.js + *_indexes
ztb/generate.py        deterministic data generator (seed 42) -> CSV
ztb/load.py            bulk load: COPY / LOAD DATA / concurrent inserts / insert_many
ztb/params.py          scenario parameters (identical for every engine, disjoint between runs)
ztb/engines/           24 scenarios: relational.py, cassandra_engine.py, mongo_engine.py
ztb/bench.py           runner: phase A (no indexes) -> build indexes -> phase B
ztb/charts.py          summary + charts
```
