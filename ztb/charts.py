"""Aggregate raw results (mean of 3 runs, std, min, max) and draw report charts.

Usage:  python -m ztb.charts
Outputs: results/summary.csv, results/summary.md, results/charts/*.png
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config  # noqa: E402

# categorical slots in fixed order (validated palette, slots 1-4); entity -> colour never changes
ENGINE_COLORS = {"postgres": "#257de0", "mysql": "#f47230", "cassandra": "#00b894", "mongo": "#f2a600"}
ENGINE_LABELS = {"postgres": "PostgreSQL", "mysql": "MySQL", "cassandra": "Cassandra", "mongo": "MongoDB"}
PHASE_COLORS = {"A_no_index": "#257de0", "B_index": "#f47230"}
PHASE_LABELS = {"A_no_index": "without indexes", "B_index": "with indexes"}
CRUD_NAMES = {"C": "CREATE", "R": "READ", "U": "UPDATE", "D": "DELETE"}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 150,
})


def load_raw():
    files = sorted(config.RESULTS_DIR.glob("raw_*_*.csv"))
    if not files:
        raise SystemExit("No results yet - run python -m ztb.bench first")
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    return df[df.scenario != "INDEX_BUILD"], df[df.scenario == "INDEX_BUILD"]


def summarize(df):
    ok = df[df.error.isna() | (df.error == "")]
    s = (ok.groupby(["engine", "size", "phase", "scenario"])["ms"]
         .agg(mean_ms="mean", std_ms="std", min_ms="min", max_ms="max", runs="count").reset_index())
    s["speedup_index"] = np.nan
    a = s[s.phase == "A_no_index"].set_index(["engine", "size", "scenario"])["mean_ms"]
    b = s[s.phase == "B_index"].set_index(["engine", "size", "scenario"])["mean_ms"]
    ratio = (a / b).rename("speedup_index").reset_index()
    s = s.drop(columns="speedup_index").merge(ratio, on=["engine", "size", "scenario"], how="left")
    return s


def grouped_bars(ax, sub, groups, series, colors, labels, key):
    n = len(series)
    width = 0.8 / n
    x = np.arange(len(groups))
    for i, sname in enumerate(series):
        vals = [sub.get((g, sname), np.nan) for g in groups]
        ax.bar(x + (i - (n - 1) / 2) * width, vals, width * 0.9, color=colors[sname], label=labels[sname],
               linewidth=0)
    ax.set_xticks(x, groups)
    ax.set_yscale("log")
    ax.set_ylabel("mean time [ms, log scale]")
    _ = key


def chart_by_crud(s, size, phase, out):
    d = s[(s["size"] == size) & (s.phase == phase)]
    engines = [e for e in ENGINE_COLORS if e in set(d.engine)]
    if d.empty:
        return
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), constrained_layout=True)
    vals = d.set_index(["scenario", "engine"])["mean_ms"].to_dict()
    for ax, op in zip(axes.ravel(), "CRUD"):
        grouped_bars(ax, vals, [f"{op}{i}" for i in range(1, 7)], engines, ENGINE_COLORS, ENGINE_LABELS, op)
        ax.set_title(CRUD_NAMES[op], loc="left", color=TEXT, fontweight="bold")
    axes[0, 0].legend(ncol=len(engines), loc="lower left", bbox_to_anchor=(0, 1.08))
    fig.suptitle(f"Mean of 3 runs per scenario - dataset {size} ({config.SIZES[size]:,} transactions), "
                 f"{PHASE_LABELS[phase]}", color=TEXT, x=0.01, ha="left")
    fig.savefig(out / f"{size}_{phase}_by_crud.png")
    plt.close(fig)


def chart_index_effect(s, size, out):
    d = s[s["size"] == size]
    engines = [e for e in ENGINE_COLORS if e in set(d.engine)]
    if not engines:
        return
    fig, axes = plt.subplots(len(engines), 1, figsize=(12, 2.6 * len(engines)), constrained_layout=True,
                             squeeze=False)
    scen = [f"{op}{i}" for op in "CRUD" for i in range(1, 7)]
    for ax, e in zip(axes[:, 0], engines):
        vals = d[d.engine == e].set_index(["scenario", "phase"])["mean_ms"].to_dict()
        grouped_bars(ax, vals, scen, list(PHASE_COLORS), PHASE_COLORS, PHASE_LABELS, e)
        ax.set_title(ENGINE_LABELS[e], loc="left", color=TEXT, fontweight="bold")
    axes[0, 0].legend(ncol=2, loc="lower left", bbox_to_anchor=(0, 1.1))
    fig.suptitle(f"Effect of secondary indexes - dataset {size}", color=TEXT, x=0.01, ha="left")
    fig.savefig(out / f"{size}_index_effect.png")
    plt.close(fig)


def chart_scaling(s, phase, out):
    sizes = [z for z in config.SIZES if z in set(s["size"]) and z != "XS"] or \
            [z for z in config.SIZES if z in set(s["size"])]
    if len(sizes) < 2:
        return
    d = s[(s.phase == phase) & s["size"].isin(sizes)]
    fig, axes = plt.subplots(4, 6, figsize=(16, 10), constrained_layout=True, sharex=True)
    xs = [config.SIZES[z] for z in sizes]
    for ax, sid in zip(axes.ravel(), [f"{op}{i}" for op in "CRUD" for i in range(1, 7)]):
        for e, col in ENGINE_COLORS.items():
            sub = d[(d.engine == e) & (d.scenario == sid)].set_index("size")["mean_ms"]
            if sub.empty:
                continue
            ax.plot(xs, [sub.get(z, np.nan) for z in sizes], color=col, lw=2, marker="o", ms=4,
                    label=ENGINE_LABELS[e])
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_title(sid, loc="left", color=TEXT, fontweight="bold")
    axes[0, 0].legend(fontsize=7)
    fig.supxlabel("transactions (log)")
    fig.supylabel("mean time [ms] (log)")
    fig.suptitle(f"Scaling with dataset size - {PHASE_LABELS[phase]}", color=TEXT, x=0.01, ha="left")
    fig.savefig(out / f"scaling_{phase}.png")
    plt.close(fig)


def main():
    raw, idx = load_raw()
    s = summarize(raw)
    out = config.RESULTS_DIR / "charts"
    out.mkdir(parents=True, exist_ok=True)
    s.to_csv(config.RESULTS_DIR / "summary.csv", index=False)

    # table view (also serves as the accessible alternative to the charts)
    lines = []
    for size in [z for z in config.SIZES if z in set(s["size"])]:
        piv = s[s["size"] == size].pivot_table(index="scenario", columns=["phase", "engine"], values="mean_ms")
        piv = piv.reindex([f"{op}{i}" for op in "CRUD" for i in range(1, 7)])
        lines.append(f"## Dataset {size} - mean ms of 3 runs\n")
        lines.append(piv.round(2).to_markdown())
        lines.append("")
        for phase in config.PHASES:
            chart_by_crud(s, size, phase, out)
        chart_index_effect(s, size, out)
    if not idx.empty:
        lines.append("## Index build time [ms]\n")
        lines.append(idx[["engine", "size", "ms"]].to_markdown(index=False))
    errors = raw[raw.error.notna() & (raw.error != "")]
    if not errors.empty:
        lines.append("\n## Errors\n")
        lines.append(errors[["engine", "size", "phase", "scenario", "error"]].to_markdown(index=False))
    (config.RESULTS_DIR / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    for phase in config.PHASES:
        chart_scaling(s, phase, out)
    print(f"Summary -> {config.RESULTS_DIR / 'summary.md'}\nCharts  -> {out}")


if __name__ == "__main__":
    main()
