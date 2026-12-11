"""Benchmark runner: 24 scenarios x 2 phases (no secondary indexes / with indexes).

Per scenario and phase: plan capture (EXPLAIN / TRACING / profiler) on its own
parameter set, 1 discarded warm-up run, then 3 measured runs.
The data must be freshly loaded (python -m ztb.load) because scenarios modify it.

Usage:  python -m ztb.bench --engine postgres --size XS
"""
import argparse
import csv
import time
import traceback
from datetime import datetime

from . import config, params
from .engines import make

CRUD = {"C": "CREATE", "R": "READ", "U": "UPDATE", "D": "DELETE"}
FIELDS = ["engine", "size", "phase", "scenario", "crud", "run", "ms", "rows", "error", "ts"]


def bench(engine: str, size: str, scenarios=None):
    scenarios = scenarios or params.SCENARIOS
    print(f"Preparing parameters for {size} ...")
    params.build(size)
    out_dir = config.RESULTS_DIR
    plan_dir = out_dir / "plans" / f"{engine}_{size}"
    plan_dir.mkdir(parents=True, exist_ok=True)
    raw = out_dir / f"raw_{engine}_{size}.csv"

    eng = make(engine)
    with raw.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        eng.drop_indexes()
        for phase_idx, phase in enumerate(config.PHASES):
            if phase_idx == 1:
                t0 = time.perf_counter()
                eng.create_indexes()
                ms = (time.perf_counter() - t0) * 1000
                print(f"  indexes built in {ms / 1000:.1f}s")
                w.writerow(dict(engine=engine, size=size, phase=phase, scenario="INDEX_BUILD", crud="DDL",
                                run=0, ms=round(ms, 3), rows="", error="", ts=datetime.now().isoformat()))
            print(f"[{engine} {size}] phase {phase}")
            for sid in scenarios:
                sets = params.for_phase(size, sid, phase_idx)
                try:
                    plan = eng.explain(sid, sets[0])
                except Exception as e:  # noqa: BLE001
                    plan = f"plan capture failed: {e!r}"
                (plan_dir / f"{phase}_{sid}.txt").write_text(plan, encoding="utf-8")
                timings = []
                for run, p in enumerate(sets[1:]):  # run 0 = warm-up
                    err, rows = "", ""
                    t0 = time.perf_counter()
                    try:
                        rows = eng.run(sid, p)
                    except Exception as e:  # noqa: BLE001 - record and continue
                        err = repr(e)[:300]
                        traceback.print_exc()
                    ms = (time.perf_counter() - t0) * 1000
                    if run == 0:
                        continue
                    timings.append(ms)
                    w.writerow(dict(engine=engine, size=size, phase=phase, scenario=sid, crud=CRUD[sid[0]],
                                    run=run, ms=round(ms, 3), rows=rows, error=err,
                                    ts=datetime.now().isoformat()))
                f.flush()
                print(f"  {sid}: avg {sum(timings) / len(timings):10.2f} ms  "
                      f"({', '.join(f'{t:.1f}' for t in timings)})  rows={rows}")
    eng.close()
    print(f"Results -> {raw}\nPlans   -> {plan_dir}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=config.ENGINES, required=True)
    ap.add_argument("--size", choices=config.SIZES, default="XS")
    ap.add_argument("--only", nargs="*", help="subset of scenarios, e.g. R1 R4")
    a = ap.parse_args()
    bench(a.engine, a.size, a.only)
