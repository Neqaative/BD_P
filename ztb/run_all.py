"""Full pipeline for one or more sizes: generate -> for each engine: start container,
load, benchmark, stop container -> charts.

Usage:  python -m ztb.run_all --sizes XS
        python -m ztb.run_all --sizes S M --engines postgres mongo
"""
import argparse
import csv
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from . import config, generate, load, bench, charts


def docker_exe():
    exe = shutil.which("docker")
    rancher = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Rancher Desktop/resources/resources/win32/bin/docker.exe"
    if exe:
        return exe
    if rancher.exists():
        return str(rancher)
    raise SystemExit("docker not found - start Rancher Desktop / Docker Desktop")


def compose(*args):
    subprocess.run([docker_exe(), "compose", *args], cwd=config.ROOT, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", nargs="+", choices=config.SIZES, default=["XS"])
    ap.add_argument("--engines", nargs="+", choices=config.ENGINES, default=config.ENGINES)
    ap.add_argument("--keep-running", action="store_true", help="do not stop containers afterwards")
    a = ap.parse_args()

    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    load_log = config.RESULTS_DIR / "load_times.csv"
    new = not load_log.exists()
    for size in a.sizes:
        if not (config.data_path(size) / "meta.json").exists():
            generate.generate(size)
        for engine in a.engines:
            compose("--profile", engine, "up", "-d", "--wait", engine)
            try:
                secs = load.load(engine, size)
                with load_log.open("a", newline="") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(["engine", "size", "seconds", "ts"])
                        new = False
                    w.writerow([engine, size, round(secs, 2), datetime.now().isoformat()])
                bench.bench(engine, size)
            finally:
                if not a.keep_running:
                    compose("--profile", engine, "stop", engine)
    charts.main()


if __name__ == "__main__":
    main()
