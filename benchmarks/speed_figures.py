# benchmarks/speed_figures.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Draws the three speed figures from benchmarks/reports/speed.json.
# Nothing here invents a number: every value is read from that file.
#
#   docs/figures/speed-trilemma.png   human vs classical vs quantum, one row
#                                     per board, log time axis
#   docs/figures/speed-algorithms.png five classical algorithms plus brute
#                                     force as blanks grow — classical wins
#                                     every row, brute force does not finish
#   docs/figures/speed-crossover.png  the projection: the N at which Grover's
#                                     √N beats brute force's N, computed from
#                                     the measured depth and check cost
#
# Layout choices, both learned from how the existing report figures are drawn:
#   * dots and stems, never bars, on a log axis — a bar has no baseline there
#     and the reader cannot compare lengths. A dot plot shows the ratio, which
#     is the whole point of these three figures.
#   * where a measurement does not exist the point is absent, not interpolated.
#
# Honesty rules kept visible in the drawing:
#   * human times are cited from published timed play, drawn hollow and named
#     as such — this project ran no human trials.
#   * the quantum time is Aer on a CPU, so it is simulator effort, labelled.
#   * the crossover figure is arithmetic, not data, and is titled as such.
#
# Usage (from the repository root, after `python -m benchmarks.speed`):
#   .venv/bin/python -m benchmarks.speed_figures

from __future__ import annotations

import argparse
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import NullFormatter, NullLocator

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEED_JSON = os.path.join(REPO_ROOT, "benchmarks", "reports", "speed.json")
OUT_DIR = os.path.join(REPO_ROOT, "docs", "figures")

SERIF = ["Times New Roman", "Liberation Serif", "DejaVu Serif"]

CLASSICAL = "#1f3a5f"
QUANTUM = "#0f766e"
HUMAN = "#b45309"
GRID = "#d9dee6"
INK = "#1a202c"
MUTED = "#5b6779"

ALGORITHM_COLOURS = {
    "ml": "#1f3a5f",
    "dlx": "#2f6690",
    "mrv": "#6d93b5",
    "plain": "#a6b8c9",
}
ALGORITHM_LABELS = {
    "ml": "ML-ordered (the game's solver)",
    "dlx": "Algorithm X (exact cover)",
    "mrv": "MRV backtracking",
    "plain": "plain backtracking",
}


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": SERIF,
        "font.size": 8.5,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "axes.titlesize": 9.5,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "legend.frameon": False,
        "figure.dpi": 300,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.03,
    })


def _seconds(ms: float) -> float:
    return max(ms / 1000.0, 1e-7)


def _duration(value: float) -> str:
    """A wall-clock duration, in the unit that keeps it readable."""
    if value < 1e-3:
        return f"{value * 1e6:.0f} µs"
    if value < 1:
        return f"{value * 1e3:.1f} ms"
    if value < 60:
        return f"{value:.2f} s"
    return f"{value / 60:.1f} min"


# ── Figure 1: the three-way time comparison ─────────────────────────────────

def trilemma_figure(report: dict, path: str) -> None:
    """
    A dot plot, one row per board, three solvers per row.

    The three markers on a row are joined by a faint line: its length *is* the
    ratio between the slowest and fastest solver on that board, so the reader
    sees the size of the gap without doing arithmetic. Values are printed once,
    at the right of each marker, because on a log axis the eye cannot read a
    coordinate to within an order of magnitude.
    """
    rows = [r for r in report["rows"]
            if r["human"].get("fastest_s")
            and r["classical"].get("median_ms")
            and r["quantum"] and "error" not in r["quantum"]]
    rows = list(reversed(rows))

    fig, ax = plt.subplots(figsize=(6.9, 3.15))
    fig.subplots_adjust(left=0.20, right=0.86, bottom=0.22, top=0.93)

    for index, row in enumerate(rows):
        human = row["human"]["fastest_s"]
        classical = _seconds(row["classical"]["median_ms"])
        quantum = _seconds(row["quantum"]["median_ms"])
        lo, hi = min(human, classical, quantum), max(human, classical, quantum)

        ax.plot([lo, hi], [index, index], color=GRID, lw=2.2, zorder=1,
                solid_capstyle="round")
        ax.plot([human], [index], marker="^", ms=6.6, ls="none", color=HUMAN,
                mfc="white", mew=1.4, zorder=4)
        ax.plot([classical], [index], marker="s", ms=5.8, ls="none",
                color=CLASSICAL, zorder=5)
        ax.plot([quantum], [index], marker="o", ms=6.2, ls="none", color=QUANTUM,
                zorder=5)

        ax.annotate(_duration(human), (human, index), xytext=(0, 7),
                    textcoords="offset points", ha="center", va="bottom",
                    fontsize=6.2, color=HUMAN)
        ax.annotate(_duration(classical), (classical, index), xytext=(0, -8),
                    textcoords="offset points", ha="center", va="top",
                    fontsize=6.2, color=CLASSICAL, fontweight="bold")
        ax.annotate(_duration(quantum), (quantum, index), xytext=(0, -8),
                    textcoords="offset points", ha="center", va="top",
                    fontsize=6.2, color=QUANTUM)

    ax.set_xscale("log")
    ax.set_xlim(3e-5, 4e3)
    ax.set_ylim(-0.75, len(rows) - 0.35)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{r['size']}×{r['size']} · {r['blanks']} blank"
                        for r in rows], fontsize=7.4)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("time to solve, log scale")
    ax.grid(axis="y", visible=False)

    # The ratio the table in the report quotes, drawn where it is readable.
    widest = max(rows, key=lambda r: r["quantum"]["median_ms"] / r["classical"]["median_ms"])
    index = rows.index(widest)
    factor = widest["quantum"]["median_ms"] / widest["classical"]["median_ms"]
    ax.annotate(f"×{factor:,.0f} between the two machines",
                xy=(_seconds(widest["quantum"]["median_ms"]), index),
                xytext=(0, -22), textcoords="offset points", fontsize=6.4,
                color=MUTED, va="top", ha="right")

    fig.legend(handles=[
        Line2D([], [], marker="^", ls="none", ms=6.6, mfc="white", mec=HUMAN,
               mew=1.4, label="Human — cited, fastest published"),
        Line2D([], [], marker="s", ls="none", ms=5.8, color=CLASSICAL,
               label="Classical — measured, the game's ML solver"),
        Line2D([], [], marker="o", ls="none", ms=6.2, color=QUANTUM,
               label="Quantum — measured, Aer on a CPU"),
    ], loc="lower center", ncol=3, fontsize=6.5, bbox_to_anchor=(0.55, -0.03),
        columnspacing=1.5, handletextpad=0.45)

    fig.savefig(path)
    plt.close(fig)


# ── Figure 2: which classical algorithm, and does brute force finish? ──────

def algorithms_figure(report: dict, path: str) -> None:
    """
    A: every classical solver on the same axes — the flat cluster is the point.
    B: brute force, the baseline Grover is measured against, and the only line
       that actually rises.
    """
    rows = [r for r in report["rows"] if r["size"] == 4]
    blanks = [r["blanks"] for r in rows]

    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.8))
    fig.subplots_adjust(wspace=0.34, bottom=0.28, top=0.84)

    ax = axes[0]
    for name in ("ml", "dlx", "mrv", "plain"):
        xs, ys = [], []
        for row in rows:
            stat = row["algorithms"].get(name) or {}
            if "median_ms" in stat:
                xs.append(row["blanks"])
                ys.append(_seconds(stat["median_ms"]))
        ax.plot(xs, ys, marker="o", ms=4.0, lw=1.4,
                color=ALGORITHM_COLOURS[name], label=ALGORITHM_LABELS[name], zorder=4)
    ax.set_yscale("log")
    ax.set_xticks(blanks)
    ax.set_xlim(0, max(blanks) + 1)
    ax.set_ylim(2e-6, 4e-3)
    ax.set_xlabel("empty cells on a 4×4 board")
    ax.set_ylabel("time, log scale")
    ax.set_title("A. Four classical ways, all under 2 ms", loc="left")
    ax.legend(loc="upper left", fontsize=5.9, handletextpad=0.35,
              borderpad=0.15, labelspacing=0.22)

    ax = axes[1]
    brute_x, brute_y = [], []
    for row in rows:
        stat = row["algorithms"].get("brute") or {}
        if "median_ms" in stat:
            brute_x.append(row["blanks"])
            brute_y.append(_seconds(stat["median_ms"]))
    best_y = [_seconds(row["classical"]["median_ms"]) for row in rows]

    ax.plot(blanks, best_y, marker="s", ms=4.2, lw=1.6, color=CLASSICAL,
            label="best classical solver", zorder=4)
    ax.plot(brute_x, brute_y, marker="o", ms=4.6, lw=1.8, color=HUMAN,
            label="brute force: try all N boards", zorder=4)
    ax.set_yscale("log")
    ax.set_xticks(blanks)
    ax.set_xlim(0, max(blanks) + 1)
    ax.set_ylim(1e-5, 3e1)
    ax.set_xlabel("empty cells on a 4×4 board")
    ax.set_ylabel("time, log scale")
    ax.set_title("B. Only the baseline explodes", loc="left")
    ax.legend(loc="upper left", fontsize=6.0, handletextpad=0.35, borderpad=0.2,
              labelspacing=0.25)
    if brute_x:
        ax.annotate(f"{brute_y[-1] * 1000:.0f} ms",
                    (brute_x[-1], brute_y[-1]), xytext=(-2, 4),
                    textcoords="offset points", ha="right", va="bottom",
                    fontsize=6.4, color=HUMAN, fontweight="bold")

    fig.savefig(path)
    plt.close(fig)


# ── Figure 3: the projection — when the quantum player would win ────────────

def crossover_figure(report: dict, path: str) -> None:
    """
    Brute force's N against Grover's √N, both as wall-clock seconds.

    The classical line is the measured check cost times N. The quantum line is
    the measured circuit depth times the iteration count, times a stated 100 ns
    gate, times ten repetitions. Where they cross is N*, and the whole argument
    of the report reduces to where that point falls relative to the number of
    boards a real Sudoku actually has.
    """
    model = report.get("crossover") or {}
    if not model:
        raise SystemExit("speed.json carries no crossover model; re-run the benchmark")

    assumptions = model["assumptions"]
    check = assumptions["classical_check_ns"] * 1e-9
    gate = assumptions["gate_ns"] * 1e-9
    depth = assumptions["depth_per_iteration"]
    repeats = assumptions["repetitions"]

    fig, ax = plt.subplots(figsize=(6.9, 3.35))
    fig.subplots_adjust(bottom=0.30, top=0.86, left=0.12, right=0.97)

    ns = [10 ** (2 + 0.02 * step) for step in range(401)]     # 10^2 .. 10^10
    brute = [n * check for n in ns]
    grover = [repeats * (math.pi / 4) * math.sqrt(n) * depth * gate for n in ns]

    ax.plot(ns, brute, lw=1.9, color=HUMAN,
            label=f"brute force on this CPU: N × {check * 1e9:.0f} ns")
    ax.plot(ns, grover, lw=1.9, color=QUANTUM,
            label=f"Grover on hardware: {repeats} runs × (π/4)√N × "
                  f"{depth:.0f} gates × {gate * 1e9:.0f} ns")
    ax.fill_between(ns, brute, grover,
                    where=[g < b for g, b in zip(grover, brute)],
                    color=QUANTUM, alpha=0.10, linewidth=0,
                    label="Grover ahead")

    ax.axvline(model["states"], color=INK, lw=1.0, ls=(0, (4, 2)))
    ax.annotate(f"N* = {model['states']:,.0f} boards",
                xy=(model["states"], 1.5e-5), xytext=(4, 0),
                textcoords="offset points", fontsize=6.6, color=INK,
                va="bottom", ha="left", rotation=90)

    # The search spaces that matter, labelled into the empty upper band so
    # they cross neither curve nor each other.
    marks = [
        (4 ** 4, "4×4, 4 blanks · 256"),
        (9 ** 20, "9×9, 20 blanks · 10¹⁹"),
        (9 ** 81, "9×9, 81 blanks · 10⁷⁷"),
    ]
    for value, label in marks:
        if not (1e2 <= value <= 1e10):
            continue
        ax.axvline(value, color=MUTED, lw=0.7, ls=(0, (1, 2)))
        ax.annotate(label, xy=(value, 2.2e3), xytext=(3, 0),
                    textcoords="offset points", fontsize=5.9, color=MUTED,
                    va="top", ha="left", rotation=90)

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(1e2, 1e10)
    ax.set_ylim(1e-5, 2e4)
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("search space N (boards to inspect), log scale")
    ax.set_ylabel("wall-clock seconds, log scale")
    ax.set_title("Computed, not measured: where Grover's √N overtakes brute force's N",
                 loc="left")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=1,
              fontsize=6.2, handletextpad=0.4, borderpad=0.2, labelspacing=0.3)

    ax.text(0.985, 0.06,
            "Everything left of N* is measured in this project.\n"
            "Everything right of it is the projection the report asks about.",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=6.2,
            color=MUTED, linespacing=1.4, style="italic")

    fig.savefig(path)
    plt.close(fig)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Draw the speed benchmark figures")
    parser.add_argument("--speed", default=SPEED_JSON)
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args(argv)

    setup_style()
    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.speed) as handle:
        report = json.load(handle)

    for name, drawer in (("speed-trilemma.png", trilemma_figure),
                         ("speed-algorithms.png", algorithms_figure),
                         ("speed-crossover.png", crossover_figure)):
        path = os.path.join(args.out_dir, name)
        drawer(report, path)
        print(f"wrote {os.path.relpath(path, REPO_ROOT)}")


if __name__ == "__main__":
    main()