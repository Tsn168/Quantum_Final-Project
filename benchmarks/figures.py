# benchmarks/figures.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Draws the two report figures from measurements that already exist on disk.
# Nothing here invents a number: every value is read from
#
#   benchmarks/reports/benchmark.json      the three-player race (harness.py)
#   docs/figures/grover-sweep.json         circuit size, ideal/noisy/ZNE (grover_sweep.py)
#   docs/figures/scaling.csv               4x4 -> 9x9 -> 16x16 scaling (experiments.scaling)
#
# Output (300 dpi PNG, sized for the report's 6.9 in text column):
#
#   docs/figures/benchmark-race.png        time, correctness, search cost
#   docs/figures/qubit-wall.png            qubit count vs the simulator cap, and
#                                          what the device does to the answer
#   docs/figures/scaling.png               search cost and qubit need vs problem size
#
# Two choices about honesty, both visible in the drawn marks:
#
#   * the human time is the harness's *simulated* typist (1800 ms per empty
#     cell). It is drawn hollow and labelled "simulated", never as a result.
#   * where a measurement does not exist (noisy sampling of the k = 2 and k = 3
#     circuits does not finish on a laptop, k = 4 is above the qubit cap) the
#     point is absent and the region is marked "not measured" rather than
#     interpolated.
#
# Usage (from the repository root, after running the harness and the sweep):
#   .venv/bin/python -m benchmarks.figures

from __future__ import annotations

import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACE_JSON = os.path.join(REPO_ROOT, "benchmarks", "reports", "benchmark.json")
SWEEP_JSON = os.path.join(REPO_ROOT, "docs", "figures", "grover-sweep.json")
SCALING_CSV = os.path.join(REPO_ROOT, "docs", "figures", "scaling.csv")
OUT_DIR = os.path.join(REPO_ROOT, "docs", "figures")

# The report's body text is Times New Roman; Liberation Serif is its metric clone.
SERIF = ["Times New Roman", "Liberation Serif", "DejaVu Serif"]

CLASSICAL = "#1f3a5f"
QUANTUM = "#0f766e"
HUMAN = "#b45309"
GRID = "#d9dee6"
INK = "#1a202c"
MUTED = "#5b6779"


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


def _time_label(value: float) -> str:
    if value < 1:
        return f"{value * 1000:.0f} µs"
    if value < 1000:
        return f"{value:.0f} ms"
    return f"{value / 1000:.1f} s"


# ── Figure 1: the three-player race ─────────────────────────────────────────

def race_figure(report: dict, path: str) -> None:
    runs = [run for suite in report["suites"] for run in suite["runs"]]
    labels = [f"{run['level'][0].upper()}{i + 1}"
              for suite in report["suites"] for i, run in enumerate(suite["runs"])]
    easy = sum(1 for run in runs if run["level"] == "easy")

    fig, axes = plt.subplots(1, 3, figsize=(6.9, 2.85),
                             gridspec_kw={"width_ratios": [1.4, 0.95, 1.25]})
    fig.subplots_adjust(wspace=0.55, bottom=0.26)

    # A. Time on a log axis, drawn as stems: a bar chart has no meaningful
    # baseline on a log scale and these values span eight orders of magnitude.
    ax = axes[0]
    for offset, (player, marker, colour, hollow) in enumerate((
            ("human", "^", HUMAN, True),
            ("classical", "s", CLASSICAL, False),
            ("quantum", "o", QUANTUM, False))):
        values = [max(run["players"][player]["time_ms"], 1e-3) for run in runs]
        xs = [i + (offset - 1) * 0.24 for i in range(len(runs))]
        ax.vlines(xs, 4e-1, values, color=colour, lw=0.9, alpha=0.5 if hollow else 0.8)
        ax.plot(xs, values, ls="none", marker=marker, ms=5.0, color=colour,
                mfc="white" if hollow else colour, mew=1.2, zorder=4)
    ax.set_yscale("log")
    ax.set_ylim(4e-1, 4e6)
    ax.set_yticks([1e0, 1e2, 1e4, 1e6])
    ax.set_yticklabels(["1 s", "100 s", "10\u2074 s", "10\u2076 s"])
    ax.set_ylabel("time from the shared race start")
    ax.set_xticks(range(len(runs)))
    ax.set_xticklabels(labels)
    ax.set_xlabel("race")
    ax.set_title("A. Time", loc="left")
    ax.grid(axis="x", visible=False)
    ax.text(easy / 2 - 0.55, 1.1e6, "Easy", fontsize=7, color=MUTED, ha="center")
    ax.text(easy + (len(runs) - easy) / 2 - 0.55, 1.1e6, "Hard", fontsize=7,
            color=MUTED, ha="center")

    # B. Correctness: one row per board, one column per solver.
    ax = axes[1]
    solvers = (("classical", CLASSICAL, "Classical"), ("quantum", QUANTUM, "Quantum"))
    for column, (player, colour, _) in enumerate(solvers):
        for row, run in enumerate(runs):
            correct = bool(run["players"][player].get("correct"))
            ax.plot([column], [row], marker="o", ms=5.4, ls="none", color=colour,
                    mfc=colour if correct else "white", mew=1.2, zorder=4)
    ax.set_xlim(-0.6, 1.6)
    ax.set_ylim(len(runs) - 0.4, -1.05)
    ax.set_xticks([0, 1])
    ax.set_xticklabels([label for _, _, label in solvers], fontsize=7.6)
    ax.set_yticks(range(len(runs)))
    ax.set_yticklabels(labels)
    ax.tick_params(axis="y", length=0)
    ax.set_title("B. Correctness", loc="left")
    ax.grid(axis="x", visible=False)
    for column, (player, colour, _) in enumerate(solvers):
        solved = sum(1 for run in runs if run["players"][player].get("correct"))
        ax.text(column, -0.62, f"{solved} / {len(runs)}", ha="center", fontsize=7.4,
                color=colour, fontweight="bold")

    # C. Search cost, each solver in its own unit. Log axis: QAOA's circuit
    # evaluations on Hard are thousands while Grover's oracle calls on Easy
    # are single digits, so a linear axis would flatten the Easy bars to
    # nothing. Both units are counts, so the axis is shared and labelled.
    ax = axes[2]
    for offset, (player, colour, _) in enumerate(
            (("classical", CLASSICAL, "check"), ("quantum", QUANTUM, "call"))):
        values = [(run["players"][player].get("search_cost") or {}).get("value") or 0
                  for run in runs]
        ax.bar([i + (offset - 0.5) * 0.34 for i in range(len(runs))], values,
               width=0.34, color=colour, edgecolor="white", linewidth=0.5, zorder=3)
    ax.set_yscale("log")
    ax.set_xticks(range(len(runs)))
    ax.set_xticklabels(labels)
    ax.set_xlabel("race")
    ax.set_ylabel("searches to answer (log)")
    ax.set_ylim(0.8, 6e4)
    ax.set_title("C. Search cost", loc="left")
    ax.grid(axis="x", visible=False)
    ax.text(easy / 2 - 0.55, 2.5e4, "Easy", fontsize=7, color=MUTED, ha="center")
    if len(runs) > easy:
        ax.text(easy + (len(runs) - easy) / 2 - 0.55, 2.5e4, "Hard",
                fontsize=7, color=MUTED, ha="center")

    fig.legend([Line2D([], [], marker="^", ls="none", ms=5.0, mfc="white", mec=HUMAN,
                       mew=1.2),
                Line2D([], [], marker="s", ls="none", ms=5.0, color=CLASSICAL),
                Line2D([], [], marker="o", ls="none", ms=5.0, color=QUANTUM)],
               ["Human (simulated typist)", "Classical ML solver",
                "Quantum solver"],
               loc="lower center", ncol=3, fontsize=6.8, bbox_to_anchor=(0.5, 0.06),
               columnspacing=1.8, handletextpad=0.5)

    fig.savefig(path)
    plt.close(fig)


# ── Figure 2: the qubit wall, and the noise on top of it ────────────────────

def wall_figure(sweep: dict, path: str) -> None:
    rows = sweep["rows"]
    cap = sweep["aer_qubit_cap"]
    k = [row["empty_cells"] for row in rows]
    ok = [row for row in rows if not row["above_cap"]]
    over = [row for row in rows if row["above_cap"]]
    measured = [row for row in rows if row["noisy"] is not None]
    ideal = [row for row in rows if row["ideal"] is not None]
    last = ideal[-1]["empty_cells"]
    top = max(row["qubits"] for row in rows) * 1.16

    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.85))
    fig.subplots_adjust(wspace=0.30, bottom=0.24)

    # A. Qubits per circuit against the simulator cap: a linear axis, because
    # the point is which side of one line each circuit falls on.
    ax = axes[0]
    ax.axhspan(cap, top, color=HUMAN, alpha=0.07, linewidth=0)
    ax.plot([row["empty_cells"] for row in ok], [row["qubits"] for row in ok],
            marker="o", ms=6, color=QUANTUM, lw=1.8, zorder=4)
    for row in over:
        ax.plot([row["empty_cells"]], [row["qubits"]], ls="none", marker="o",
                ms=6.4, mfc="white", mec=QUANTUM, mew=1.6, zorder=5)
    ax.axhline(cap, color=HUMAN, lw=1.0, ls=(0, (4, 2)))
    ax.text(min(k) - 0.25, cap + top * 0.015, f"simulator cap, {cap} qubits",
            fontsize=6.8, color=HUMAN)
    ax.text(max(k) - 0.1, top * 0.985, "cannot run", fontsize=6.8, color=HUMAN,
            style="italic", ha="right", va="top")
    for row in rows:
        below = row["qubits"] < cap
        if row in over:
            # Left of the marker, so the label stays clear of the cap line.
            ax.annotate(f"{row['qubits']}q", (row["empty_cells"], row["qubits"]),
                        xytext=(-10, 0), textcoords="offset points",
                        ha="right", va="center", fontsize=6.9,
                        color=QUANTUM, fontweight="bold")
        else:
            ax.annotate(f"{row['qubits']}q", (row["empty_cells"], row["qubits"]),
                        xytext=(0, 8), textcoords="offset points",
                        ha="center", va="bottom", fontsize=6.9,
                        color=QUANTUM, fontweight="bold")
        if len(rows) <= 6:
            ax.annotate(f"depth {row['circuit_depth']:,}",
                        (row["empty_cells"], row["qubits"]),
                        xytext=(0, -8 if below else -20), textcoords="offset points",
                        ha="center", va="top", fontsize=6.2, color=MUTED)
    ax.set_xlim(min(k) - 0.5, max(k) + 0.5)
    ax.set_ylim(0, top)
    ax.set_xticks(k)
    ax.set_xlabel("empty cells Grover searches (k)")
    ax.set_ylabel("qubits, data + oracle ancilla")
    ax.set_title("A. One more cell, a bigger circuit", loc="left")
    ax.grid(axis="x", visible=False)

    # B. P(correct) ideal vs. the device calibration, plus Mitiq's estimate.
    ax = axes[1]
    ax.plot([row["empty_cells"] for row in ideal],
            [row["ideal"]["p_correct"] for row in ideal], marker="s", ms=5.4,
            color=CLASSICAL, lw=1.7, zorder=4)
    for row in ideal:
        ax.annotate(f"{row['ideal']['p_correct']:.2f}",
                    (row["empty_cells"], row["ideal"]["p_correct"]),
                    xytext=(0, 7), textcoords="offset points", ha="center",
                    fontsize=6.9, color=CLASSICAL)
    if measured:
        # Every noisy point that was sampled: the degradation grows with k.
        ax.plot([row["empty_cells"] for row in measured],
                [row["noisy"]["p_correct"] for row in measured],
                marker="o", ms=5.6, color=HUMAN, lw=1.2, ls=(0, (2, 2)), zorder=5)
        for row in measured:
            ax.vlines(row["empty_cells"], row["noisy"]["p_correct"],
                      row["ideal"]["p_correct"], color=HUMAN, lw=0.9,
                      ls=(0, (2, 2)))
            p = row["noisy"]["p_correct"]
            if p > 0.08:
                ax.annotate(f"{p:.2f}", (row["empty_cells"], p),
                            xytext=(-9, 0), textcoords="offset points",
                            ha="right", va="center", fontsize=6.9, color=HUMAN)
            else:
                ax.annotate(f"{p:.2f}", (row["empty_cells"], p),
                            xytext=(0, 8), textcoords="offset points",
                            ha="center", va="bottom", fontsize=6.9, color=HUMAN)
        for row in measured:
            if row["mitigated"] is not None:
                ax.plot([row["empty_cells"]], [row["mitigated"]], marker="D",
                        ms=5.4, color=QUANTUM, ls="none", zorder=6)
        row = measured[0]
        x = row["empty_cells"]
        fixed = row["mitigated"]
        if fixed is not None:
            ax.annotate(f"{fixed:.2f} after ZNE ({row['recovery'] * 100:.0f}% of the gap)",
                        (x, fixed), xytext=(10, 8), textcoords="offset points",
                        ha="left", va="bottom", fontsize=6.5, color=QUANTUM)
    ax.axvspan(last + 0.45, max(k) + 0.35, color=MUTED, alpha=0.07, linewidth=0)
    ax.text(last + 0.62, 0.55, "not measured", fontsize=6.5, color=MUTED, va="center")
    ax.set_xlim(min(k) - 0.3, max(k) + 0.35)
    ax.set_ylim(0, 1.12)
    ax.set_xticks(k)
    ax.set_xlabel("empty cells Grover searches (k)")
    ax.set_ylabel("P(measured board is the answer)")
    ax.set_title("B. What the device does to the answer", loc="left")
    fig.legend(handles=[
        Line2D([], [], marker="s", ls="-", color=CLASSICAL, ms=5.4,
               label="ideal simulator"),
        Line2D([], [], marker="o", ls="none", color=HUMAN, ms=6,
               label="noisy: FakeKolkata calibration"),
        Line2D([], [], marker="D", ls="none", color=QUANTUM, ms=5.6,
               label="Mitiq zero-noise extrapolation"),
    ], loc="lower center", ncol=3, fontsize=6.6, bbox_to_anchor=(0.5, 0.04),
        columnspacing=1.8, handletextpad=0.5)

    fig.savefig(path)
    plt.close(fig)


# ── Figure 3: scaling, search cost and qubit need against problem size ──────

def scaling_figure(rows: list[dict], path: str) -> None:
    """
    Draw the scaling figure from docs/figures/scaling.csv.

    A: Grover's oracle calls against brute force on the 4x4 board as k empty
       cells grows. Both axes are logarithmic because the two curves are N and
       sqrt(N): on a log-log plot the gap between them is the speed-up, and it
       widens with k. That widening is the whole claim.
    B: qubits to encode a full board at 4x4, 9x9 and 16x16 against the QAOA
       sub-problem that actually runs, on a log qubit axis with the 27-qubit
       device drawn across it. Markers, not bars: on a log axis a bar has no
       meaningful baseline, and the question here is which side of one line
       each scheme falls on.
    """
    from matplotlib.ticker import NullFormatter, NullLocator

    grover = [row for row in rows if row["algorithm"] == "grover"]
    full = [row for row in rows if row["algorithm"] == "full-board"]
    qaoa = [row for row in rows if row["algorithm"] == "qaoa"]
    device = 27

    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.85))
    fig.subplots_adjust(wspace=0.30, bottom=0.26)

    # ── A. sqrt(N) against N ──
    ax = axes[0]
    k = [int(row["empty_cells"]) for row in grover]
    brute = [int(row["brute_force"]) for row in grover]
    calls = [int(row["quantum_cost"]) for row in grover]
    ax.plot(k, brute, marker="o", ms=5, color=HUMAN, lw=1.7,
            label="brute force: all N boards", zorder=4)
    ax.plot(k, calls, marker="o", ms=5, color=QUANTUM, lw=1.7,
            label="Grover: (pi/4)·sqrt(N) oracle calls", zorder=4)
    ax.fill_between(k, calls, brute, color=QUANTUM, alpha=0.08, linewidth=0)

    widest = grover[-1]
    ax.text(0.97, 0.05, f"{float(widest['speedup']):.0f}× fewer calls at k={widest['empty_cells']}",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=6.4,
            color=QUANTUM)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(0.85, 9.6)
    ax.set_ylim(0.7, 2e5)
    ax.set_xticks([1, 2, 3, 4, 6, 8])
    ax.set_xticklabels(["1", "2", "3", "4", "6", "8"])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("empty cells Grover searches (k)")
    ax.set_ylabel("searches to answer (log)")
    ax.set_title("A. Grover's √N against brute force", loc="left")
    ax.legend(loc="upper left", fontsize=6.5, handletextpad=0.4, borderpad=0.15)

    # ── B. The scheme that fits and the scheme that cannot ──
    ax = axes[1]
    boards = [row["level"] for row in full]
    xs = list(range(len(boards)))
    ax.axhspan(device, 3000, color=HUMAN, alpha=0.06, linewidth=0)

    ax.plot(xs, [int(row["qubits"]) for row in full], marker="o", ms=6.5,
            color=CLASSICAL, lw=1.6, label="full board encoded")
    for x, row in zip(xs, full):
        ax.annotate(f"{int(row['qubits'])}q", (x, int(row["qubits"])),
                    xytext=(0, 9), textcoords="offset points", ha="center",
                    fontsize=6.6, color=CLASSICAL, fontweight="bold")

    qaoa_x, qaoa_lo, qaoa_hi = [], [], []
    for index, level in enumerate(boards):
        sizes = sorted(int(row["qubits"]) for row in qaoa if row["level"] == level)
        if sizes:
            qaoa_x.append(index)
            qaoa_lo.append(sizes[0])
            qaoa_hi.append(sizes[-1])
    ax.vlines(qaoa_x, qaoa_lo, qaoa_hi, color=QUANTUM, lw=1.4)
    ax.plot(qaoa_x, qaoa_hi, marker="D", ms=5.2, ls="none", color=QUANTUM,
            label="QAOA sub-problem")
    for x, low, high in zip(qaoa_x, qaoa_lo, qaoa_hi):
        label = f"{low}q" if low == high else f"{low}–{high}q"
        ax.annotate(label, (x, (low + high) / 2), xytext=(11, 0),
                    textcoords="offset points", ha="left", va="center",
                    fontsize=6.4, color=QUANTUM)

    ax.axhline(device, color=HUMAN, lw=1.0, ls=(0, (4, 2)))
    ax.annotate(f"{device}-qubit device", xy=(0.55, device), xytext=(0, 4),
                textcoords="offset points", fontsize=6.5, color=HUMAN)
    ax.text(0.30, 260, "above the device:\ncannot run",
            fontsize=6.4, color=HUMAN, style="italic", ha="left", va="top",
            linespacing=1.3)

    ax.set_yscale("log")
    ax.set_ylim(4.2, 5200)
    ax.set_xticks(xs)
    ax.set_xticklabels(boards)
    ax.set_xlim(-0.55, len(boards) - 0.45)
    ax.set_xlabel("board size")
    ax.set_ylabel("qubits to encode (log)")
    ax.set_title("B. What fits, and what cannot", loc="left")
    ax.legend(loc="upper left", fontsize=6.4, handletextpad=0.4, borderpad=0.2,
              labelspacing=0.25, ncol=2, columnspacing=1.0,
              bbox_to_anchor=(-0.01, 1.02))
    ax.grid(axis="x", visible=False)

    fig.savefig(path)
    plt.close(fig)


def _read_scaling(path: str) -> list[dict]:
    import csv

    with open(path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    # The CSV writes every column for every algorithm; keep the ones the
    # figure uses and drop the blanks so int() never sees "".
    keys = ("algorithm", "level", "empty_cells", "qubits", "brute_force",
            "quantum_cost", "speedup", "circuit_evaluations", "grover_calls")
    return [{key: row[key] for key in keys if row.get(key)} for row in rows]


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Draw the report's benchmark figures")
    parser.add_argument("--race", default=RACE_JSON)
    parser.add_argument("--sweep", default=SWEEP_JSON)
    parser.add_argument("--scaling", default=SCALING_CSV)
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args(argv)

    setup_style()
    os.makedirs(args.out_dir, exist_ok=True)

    with open(args.race) as handle:
        race = json.load(handle)
    with open(args.sweep) as handle:
        sweep = json.load(handle)

    race_path = os.path.join(args.out_dir, "benchmark-race.png")
    wall_path = os.path.join(args.out_dir, "qubit-wall.png")
    race_figure(race, race_path)
    wall_figure(sweep, wall_path)
    print(f"wrote {os.path.relpath(race_path, REPO_ROOT)}")
    print(f"wrote {os.path.relpath(wall_path, REPO_ROOT)}")

    if os.path.exists(args.scaling):
        scaling_path = os.path.join(args.out_dir, "scaling.png")
        scaling_figure(_read_scaling(args.scaling), scaling_path)
        print(f"wrote {os.path.relpath(scaling_path, REPO_ROOT)}")
    else:
        print(f"skipped scaling figure: {os.path.relpath(args.scaling, REPO_ROOT)} missing")


if __name__ == "__main__":
    main()
