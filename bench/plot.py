import argparse
import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def read_summary(summary_path: Path) -> list[dict[str, str]]:
    if not summary_path.exists():
        return []
    with summary_path.open("r", encoding="utf-8") as fh:
        # Keep the latest run per tag if experiments were re-run.
        by_tag: dict[str, dict[str, str]] = {}
        for row in csv.DictReader(fh):
            by_tag[row["tag"]] = row
        return list(by_tag.values())


def plot_experiment_a(summary: list[dict[str, str]], results_dir: Path) -> None:
    rows_a = [r for r in summary if r["tag"].startswith("A_")]
    if not rows_a:
        return

    by_rep: dict[int, list[dict[str, str]]] = defaultdict(list)
    for row in rows_a:
        by_rep[int(row["replicas"])].append(row)
    for rep in by_rep:
        by_rep[rep].sort(key=lambda r: int(r["concurrency"]))

    # 1. p95 Latency vs Concurrency
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for rep, items in sorted(by_rep.items()):
        xs = [int(i["concurrency"]) for i in items]
        ys = [float(i["p95_ms"]) for i in items]
        ax.plot(xs, ys, marker="o", linewidth=2, label=f"{rep} replica(s)")
    ax.set_title("Experiment A: p95 Latency vs Concurrency (smol135)")
    ax.set_xlabel("Concurrency (simultaneous clients)")
    ax.set_ylabel("p95 Latency (ms)")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend()
    fig.tight_layout()
    fig.savefig(results_dir / "A_latency_p95.png", dpi=150)
    plt.close(fig)

    # 2. Throughput vs Concurrency
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for rep, items in sorted(by_rep.items()):
        xs = [int(i["concurrency"]) for i in items]
        ys = [float(i["throughput_rps"]) for i in items]
        ax.plot(xs, ys, marker="s", linewidth=2, label=f"{rep} replica(s)")
    ax.set_title("Experiment A: Throughput vs Concurrency (smol135)")
    ax.set_xlabel("Concurrency (simultaneous clients)")
    ax.set_ylabel("Throughput (requests/sec)")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend()
    fig.tight_layout()
    fig.savefig(results_dir / "A_throughput.png", dpi=150)
    plt.close(fig)

    # 3. Worker request distribution across 2-replica runs
    r2_items = sorted(by_rep.get(2, []), key=lambda r: int(r["concurrency"]))
    if not r2_items:
        return
    counts_by_tag: dict[str, dict[str, int]] = {}
    all_workers: set[str] = set()
    for item in r2_items:
        tag = item["tag"]
        req_csv = results_dir / f"{tag}.csv"
        if not req_csv.exists():
            continue
        wcounts: dict[str, int] = defaultdict(int)
        with req_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                addr = r.get("worker_addr") or "unknown"
                if r.get("ok") == "True":
                    wcounts[addr] += 1
                    all_workers.add(addr)
        counts_by_tag[tag] = dict(wcounts)

    if counts_by_tag and all_workers:
        tags = list(counts_by_tag.keys())
        workers = sorted(all_workers)
        fig, ax = plt.subplots(figsize=(7, 4.5))
        bottoms = [0] * len(tags)
        for worker in workers:
            vals = [counts_by_tag[t].get(worker, 0) for t in tags]
            ax.bar(tags, vals, bottom=bottoms, label=worker)
            bottoms = [b + v for b, v in zip(bottoms, vals)]
        ax.set_title("Experiment A: Nginx least_conn Worker Distribution (2 Replicas)")
        ax.set_ylabel("Completed Requests")
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        ax.legend(title="X-Upstream-Addr")
        fig.tight_layout()
        fig.savefig(results_dir / "A_worker_split.png", dpi=150)
        plt.close(fig)


def plot_experiment_b(summary: list[dict[str, str]], results_dir: Path) -> None:
    order = ["B0_baseline", "B1_noisy_limits_on", "B2_noisy_limits_off"]
    by_tag = {r["tag"]: r for r in summary}
    present = [by_tag[t] for t in order if t in by_tag]
    if not present:
        return

    labels = [r["tag"] for r in present]
    p50s = [float(r["p50_ms"]) for r in present]
    p95s = [float(r["p95_ms"]) for r in present]
    xs = list(range(len(labels)))
    width = 0.35

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.bar([x - width / 2 for x in xs], p50s, width, label="p50 (ms)")
    ax.bar([x + width / 2 for x in xs], p95s, width, label="p95 (ms)")
    ax.set_xticks(xs)
    ax.set_xticklabels(labels)
    ax.set_title("Experiment B: Noisy Neighbor Impact on Inference Latency")
    ax.set_ylabel("Latency (ms)")
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    ax.legend()
    fig.tight_layout()
    fig.savefig(results_dir / "B_latency.png", dpi=150)
    plt.close(fig)

    # CPU timeline for B1 vs B2
    b1_stats = results_dir / "stats_B1_noisy_limits_on.csv"
    b2_stats = results_dir / "stats_B2_noisy_limits_off.csv"
    available = [(p, title) for p, title in [
        (b1_stats, "B1: Noisy Neighbor + cgroups Limits ON"),
        (b2_stats, "B2: Noisy Neighbor + cgroups Limits OFF"),
    ] if p.exists()]
    if not available:
        return

    fig, axes = plt.subplots(len(available), 1, figsize=(8, 3.8 * len(available)), sharex=False)
    if len(available) == 1:
        axes = [axes]

    for ax, (csv_path, title) in zip(axes, available):
        series: dict[str, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
        t0: datetime | None = None
        with csv_path.open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                cname = row["container"]
                if "smol135" not in cname and "noisy" not in cname:
                    continue
                ts = datetime.fromisoformat(row["ts"])
                if t0 is None:
                    t0 = ts
                sec = (ts - t0).total_seconds()
                series[cname][0].append(sec)
                series[cname][1].append(float(row["cpu_pct"]))
        for cname, (ts_list, cpu_list) in sorted(series.items()):
            ax.plot(ts_list, cpu_list, linewidth=1.6, label=cname)
        ax.set_title(title)
        ax.set_xlabel("Elapsed Time (s)")
        ax.set_ylabel("CPU %")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(results_dir / "B_cpu_timeline.png", dpi=150)
    plt.close(fig)


def plot_experiment_c(summary: list[dict[str, str]], results_dir: Path) -> None:
    rows_c = [r for r in summary if r["tag"].startswith("C_")]
    if not rows_c:
        return

    models = [r["model"] for r in rows_c]
    tok_s = [float(r["avg_tok_s"]) for r in rows_c]
    peak_ram: list[float] = []

    for r in rows_c:
        stats_file = results_dir / f"stats_{r['tag']}.csv"
        model_key = r["model"]
        max_mib = 0.0
        if stats_file.exists():
            with stats_file.open("r", encoding="utf-8") as fh:
                for srow in csv.DictReader(fh):
                    if model_key in srow["container"]:
                        max_mib = max(max_mib, float(srow["mem_used_mib"]))
        peak_ram.append(round(max_mib, 1))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9, 4.2))
    ax1.bar(models, tok_s, color="#2563eb")
    ax1.set_title("Throughput Speed (tokens/s)")
    ax1.set_ylabel("Avg tokens/s")
    ax1.grid(True, axis="y", linestyle="--", alpha=0.4)

    ax2.bar(models, peak_ram, color="#0d9488")
    ax2.set_title("Peak Worker RAM Footprint")
    ax2.set_ylabel("Memory (MiB)")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.4)

    fig.suptitle("Experiment C: Lightweight CPU Model Comparison (c=1)")
    fig.tight_layout()
    fig.savefig(results_dir / "C_models.png", dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate PNG plots from benchmark CSVs")
    parser.add_argument("--results-dir", default="bench/results")
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    summary = read_summary(results_dir / "summary.csv")
    if not summary:
        print(f"No summary.csv found in {results_dir}; nothing to plot.")
        return

    plot_experiment_a(summary, results_dir)
    plot_experiment_b(summary, results_dir)
    plot_experiment_c(summary, results_dir)
    print(f"Plots written to {results_dir}")


if __name__ == "__main__":
    main()
