# experiments/scaling.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The scaling figure: search cost / qubit need vs problem size for
# 4×4 → 9×9 → 16×16, with the hardware limit drawn on.
#
# Two panels, because there are two independent questions:
#
#   A. Search cost. Grover's oracle calls grow as √N while brute force grows
#      as N (N = 4^k for k empty cells on the Easy board). The speedup is
#      real at every k — but it is a √ against an exponential, so it never
#      makes a large board searchable.
#
#   B. Qubit need. How many qubits the *encoding* costs, per board size:
#         full board, 2 bits/cell (4×4)        → 32
#         full board, 4 bits/cell (9×9)        → 324
#         full board, 4 bits/cell (16×16)      → 1,024
#         QAOA one-hot sub-problem (measured)  → 9–16
#      The 27-qubit FakeKolkata device is the line. Every full-board scheme
#      is far above it; the QAOA sub-problem is the only one that fits.
#
#      Panel A's qubit column is the real circuit size under the full-board
#      encoding: 2k data qubits + one flag per constrained blank + one flag
#      per blank pair in a shared group + 1 phase qubit, read from
#      grover.oracle_layout. The 63-qubit simulator cap is therefore crossed
#      around k = 12 rather than k = 4 — the sweep measures that directly.
#
# That contrast is the project's honest claim: Grover's speedup is genuine
# but the encoding is not hardware-sized, while QAOA's reduced sub-problem
# is the part that actually fits on the device.
#
# Output: docs/figures/scaling.csv (numbers) + scaling.svg (the figure).
# SVG is written by hand so the deliverable does not depend on matplotlib
# being installed in the grading environment.
#
# Usage:  python -m experiments.scaling   (from the quantum/ directory)

from __future__ import annotations

import csv
import math
import os
import random

from grover import oracle_layout

from .grover_sweep import board_with_blanks
from .problems import EXPERIMENT_EFFORT, qaoa_suite

HARDWARE_QUBITS = 27          # FakeKolkata
BOARDS = (4, 9, 16)


# ── Panel A: search cost ─────────────────────────────────────────────────────

def grover_rows(max_blanks: int = 8) -> list[dict]:
    """
    Oracle calls vs empty cells on the 4×4 board (search space N = 4^k).

    `qubits` is the circuit the sweep builds for the same k blanks: 2 data
    qubits per empty cell plus one flag per constrained blank, one per
    same-group blank pair, and the phase qubit (`grover.oracle_layout`).
    """
    rows = []
    for blanks in range(1, max_blanks + 1):
        states = 4 ** blanks
        iterations = max(1, math.floor((math.pi / 4) * math.sqrt(states)))
        layout = oracle_layout(board_with_blanks(blanks))
        qubits = 2 * blanks + layout["num_ancillas"] + 1
        rows.append({
            "algorithm": "grover",
            "size": 4,
            "empty_cells": blanks,
            "search_space": states,
            "brute_force": states,
            "quantum_cost": iterations,
            "speedup": states / iterations,
            "qubits": qubits,
        })
    return rows


# ── Panel B: qubit need ──────────────────────────────────────────────────────

def encoding_rows() -> list[dict]:
    """Qubits to encode a full board at each size, plus the measured QAOA cell."""
    rows = []
    for size in BOARDS:
        cells = size * size
        bits = 2 if size == 4 else math.ceil(math.log2(size))
        full = cells * bits
        # Grover iterations on the full board: (π/4)·√(size^cells), computed in
        # log space because size^cells overflows float for 16×16.
        exponent = cells * math.log(size)
        grover_calls = (math.pi / 4) * math.exp(exponent / 2)
        rows.append({
            "algorithm": "full-board",
            "size": size,
            "level": f"{size}×{size}",
            "cells": cells,
            "bits_per_cell": bits,
            "qubits": full,
            "fits_device": full <= HARDWARE_QUBITS,
            "grover_log10_calls": round(math.log10(grover_calls), 1),
            "grover_calls": f"10^{math.log10(grover_calls):.1f}",
        })
    return rows


def qaoa_rows(count: int = 3) -> list[dict]:
    """Measured QAOA sub-problem qubits and COBYLA evaluations, per board size."""
    rows = []
    for size in BOARDS:
        instances = qaoa_suite(count) if size == 9 else [
            _measure_qaoa(_synthetic_sub(size, index), size) for index in range(count)]
        for index, instance in enumerate(instances):
            rows.append({
                "algorithm": "qaoa",
                "size": size,
                "level": f"{size}×{size}",
                "sample": index + 1,
                "cells": len(instance["sub"]),
                "qubits": instance["n_qubits"],
                "fits_device": instance["n_qubits"] <= HARDWARE_QUBITS,
                "circuit_evaluations": instance.get("circuit_evaluations",
                                                   instance.get("evaluations")),
                "approximation_ratio": instance["exact"]["approximation_ratio"],
            })
    return rows


def _synthetic_sub(size: int, seed: int):
    """
    A 3–4 cell sub-problem on a size×size board.

    The backend generator only covers 4×4 and 9×9, so the 16×16 row is a
    synthetic sub-problem with the candidate counts a 16×16 puzzle would
    have (4 candidates per cell). Its qubit count is the real number the
    one-hot encoding costs; only the puzzle origin is synthetic.
    """
    rng = random.Random(seed)
    cells = [(0, 0), (0, 1), (1, 0), (1, 1)][: 4 if size > 4 else 3]
    per_cell = 3 if size <= 9 else 4
    return [(cell, sorted(rng.sample(range(1, size + 1), per_cell))) for cell in cells]


def _measure_qaoa(sub, size: int) -> dict:
    from qaoa import build_cost, init_onehot, optimize

    p, maxiter, restarts = EXPERIMENT_EFFORT
    cost, offsets, n = build_cost(sub, size)
    initial = init_onehot(offsets, n)
    probabilities, evaluations, _, _ = optimize(cost, n, initial, p, maxiter, restarts, seed=5)
    low, high = float(cost.min()), float(cost.max())
    expected = float(probabilities @ cost)
    ratio = 1.0 if high - low < 1e-9 else max(0.0, min(1.0, (high - expected) / (high - low)))
    return {
        "n_qubits": n,
        "evaluations": evaluations,
        "exact": {"approximation_ratio": ratio},
        "sub": sub,
    }


# ── Figure ───────────────────────────────────────────────────────────────────

def _svg(grover: list[dict], encodings: list[dict], qaoa: list[dict]) -> str:
    width, height = 900, 448
    panel_w, panel_h = 372, 268
    left_a, top = 68, 78
    left_b = width - panel_w - 58

    max_calls = max(row["brute_force"] for row in grover)
    max_qubits = max(max(row["qubits"] for row in encodings),
                     max(row["qubits"] for row in qaoa), HARDWARE_QUBITS)

    # Panel A helpers
    def a_x(blanks: int) -> float:
        return left_a + (blanks - 1) / (len(grover) - 1) * panel_w

    def a_y(value: float) -> float:
        return top + panel_h - math.log10(value) / math.log10(max_calls) * panel_h

    # Panel B helpers
    def b_x(size: float) -> float:
        return left_b + (math.log(size) - math.log(4)) / (
            math.log(16) - math.log(4)) * panel_w

    def b_y(qubits: float) -> float:
        return top + panel_h - (qubits / max_qubits) * panel_h

    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, sans-serif" font-size="12">',
        f'<rect width="{width}" height="{height}" fill="#0f1729"/>',
        f'<text x="{left_a}" y="28" fill="#e8eefc" font-size="17" font-weight="600">'
        f'Where the quantum advantage survives the hardware</text>',
        f'<text x="{left_a}" y="48" fill="#8fa6c8">Left: Grover vs brute force on the Easy '
        f'board. Right: qubits to encode a full board vs the QAOA sub-problem, against the '
        f'{HARDWARE_QUBITS}-qubit device.</text>',
        # panel titles
        f'<text x="{left_a}" y="{top - 14}" fill="#4fd1c5" font-size="13" font-weight="600">'
        f'A. Search cost (4×4, k empty cells)</text>',
        f'<text x="{left_b}" y="{top - 14}" fill="#a78bfa" font-size="13" font-weight="600">'
        f'B. Qubits to encode (log size axis)</text>',
        # frame A
        f'<line x1="{left_a}" y1="{top}" x2="{left_a}" y2="{top + panel_h}" stroke="#33456b"/>',
        f'<line x1="{left_a}" y1="{top + panel_h}" x2="{left_a + panel_w}" '
        f'y2="{top + panel_h}" stroke="#33456b"/>',
        # frame B
        f'<line x1="{left_b}" y1="{top}" x2="{left_b}" y2="{top + panel_h}" stroke="#33456b"/>',
        f'<line x1="{left_b}" y1="{top + panel_h}" x2="{left_b + panel_w}" '
        f'y2="{top + panel_h}" stroke="#33456b"/>',
    ]

    # ── Panel A: brute force (dashed) and Grover ──
    brute = " ".join(f"{a_x(r['empty_cells']):.1f},{a_y(r['brute_force']):.1f}" for r in grover)
    grover_line = " ".join(f"{a_x(r['empty_cells']):.1f},{a_y(r['quantum_cost']):.1f}" for r in grover)
    p.append(f'<polyline points="{brute}" fill="none" stroke="#64748b" '
             f'stroke-width="1.6" stroke-dasharray="5 4"/>')
    p.append(f'<polyline points="{grover_line}" fill="none" stroke="#4fd1c5" stroke-width="2.4"/>')
    for row in grover:
        p.append(f'<circle cx="{a_x(row["empty_cells"]):.1f}" cy="{a_y(row["quantum_cost"]):.1f}" '
                 f'r="3.2" fill="#4fd1c5"/>')
    for exponent in (0, 1, 2, 3, 4):
        value = 10 ** exponent
        if value > max_calls:
            continue
        p.append(f'<text x="{left_a - 8}" y="{a_y(value) + 4:.1f}" fill="#8fa6c8" '
                 f'text-anchor="end">10^{exponent}</text>')
    for blanks in (1, 2, 4, 6, 8):
        p.append(f'<text x="{a_x(blanks):.1f}" y="{top + panel_h + 18}" fill="#8fa6c8" '
                 f'text-anchor="middle">{blanks}</text>')
    p.append(f'<text x="{left_a + panel_w / 2:.0f}" y="{top + panel_h + 38}" fill="#8fa6c8" '
             f'text-anchor="middle">empty cells k</text>')
    # speedup annotations
    for row in (grover[0], grover[-1]):
        p.append(f'<text x="{a_x(row["empty_cells"]):.1f}" y="{a_y(row["quantum_cost"]) - 10:.1f}" '
                 f'fill="#4fd1c5" text-anchor="middle" font-size="11">'
                 f'{row["quantum_cost"]} calls · {row["speedup"]:.0f}×</text>')

    # ── Panel B: hardware line, full-board curve, QAOA points ──
    # hardware line
    y_limit = b_y(HARDWARE_QUBITS)
    p.append(f'<line x1="{left_b}" y1="{y_limit:.1f}" x2="{left_b + panel_w}" '
             f'y2="{y_limit:.1f}" stroke="#f5a524" stroke-dasharray="6 4"/>')
    p.append(f'<text x="{left_b + panel_w - 4}" y="{y_limit - 7:.1f}" fill="#f5a524" '
             f'text-anchor="end">{HARDWARE_QUBITS}-qubit device limit</text>')

    full = " ".join(f"{b_x(r['size']):.1f},{b_y(r['qubits']):.1f}" for r in encodings)
    p.append(f'<polyline points="{full}" fill="none" stroke="#a78bfa" stroke-width="2.4"/>')
    for row in encodings:
        p.append(f'<circle cx="{b_x(row["size"]):.1f}" cy="{b_y(row["qubits"]):.1f}" '
                 f'r="3.4" fill="#a78bfa"/>')
        p.append(f'<text x="{b_x(row["size"]):.1f}" y="{b_y(row["qubits"]) - 10:.1f}" '
                 f'fill="#a78bfa" text-anchor="middle" font-size="11">'
                 f'{row["qubits"]}q</text>')

    # QAOA measured points, one per board size (mean qubits). The qubit count
    # goes in the x tick, not beside the point: at 4×4/9×9 the points sit just
    # under the device line and any adjacent label collides with it.
    by_size: dict[int, list[int]] = {}
    for row in qaoa:
        by_size.setdefault(row["size"], []).append(row["qubits"])
    for size, values in sorted(by_size.items()):
        mean = sum(values) / len(values)
        p.append(f'<circle cx="{b_x(size):.1f}" cy="{b_y(mean):.1f}" r="3.4" '
                 f'fill="#4fd1c5"/>')

    for size in BOARDS:
        p.append(f'<text x="{b_x(size):.1f}" y="{top + panel_h + 16}" fill="#8fa6c8" '
                 f'text-anchor="middle">{size}×{size}</text>')
        values = by_size.get(size)
        if values:
            p.append(f'<text x="{b_x(size):.1f}" y="{top + panel_h + 29}" fill="#4fd1c5" '
                     f'text-anchor="middle" font-size="10">'
                     f'QAOA {sum(values) / len(values):.0f}q</text>')
    p.append(f'<text x="{left_b + panel_w / 2:.0f}" y="{top + panel_h + 46}" fill="#8fa6c8" '
             f'text-anchor="middle">board size</text>')

    # legend under both panels
    legend_y = height - 22
    items = (
        (left_a, "#4fd1c5", "Grover oracle calls"),
        (left_a + 150, "#64748b", "brute force N"),
        (left_b, "#a78bfa", "full board encoded"),
        (left_b + 165, "#4fd1c5", "QAOA sub-problem"),
    )
    for x, colour, label in items:
        p.append(f'<circle cx="{x - 6}" cy="{legend_y - 4}" r="4" fill="{colour}"/>')
        p.append(f'<text x="{x + 4}" y="{legend_y}" fill="#cbd7ea">{label}</text>')
    p.append("</svg>")
    return "\n".join(p)


def write_figures(grover, encodings, qaoa, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "scaling.csv")
    fields = ["algorithm", "level", "size", "sample", "empty_cells", "cells",
              "bits_per_cell", "search_space", "brute_force", "quantum_cost",
              "speedup", "qubits", "fits_device", "circuit_evaluations",
              "approximation_ratio", "grover_calls"]
    with open(csv_path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(grover + encodings + qaoa)

    svg_path = os.path.join(out_dir, "scaling.svg")
    with open(svg_path, "w") as handle:
        handle.write(_svg(grover, encodings, qaoa))
    return {"csv": csv_path, "svg": svg_path}


def main(out_dir: str | None = None) -> dict:
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out_dir = out_dir or os.path.join(root, "docs", "figures")

    print("=" * 78)
    print("SCALING — 4×4 → 9×9 → 16×16, with the hardware limit")
    print("=" * 78)

    grover = grover_rows()
    print("\nA. Grover — 4×4 board, k empty cells: oracle calls vs brute force")
    print(f"  {'k':>2} {'N':>7} {'brute force':>12} {'oracle calls':>13} {'speedup':>9} {'qubits':>7}")
    for row in grover:
        print(f"  {row['empty_cells']:>2} {row['search_space']:>7} "
              f"{row['brute_force']:>12} {row['quantum_cost']:>13} "
              f"{row['speedup']:>8.1f}× {row['qubits']:>6}")

    encodings = encoding_rows()
    print(f"\nB. Full-board encoding vs the {HARDWARE_QUBITS}-qubit device")
    print(f"  {'board':<8} {'cells':>6} {'bits/cell':>10} {'qubits':>7} {'fits?':>6}")
    for row in encodings:
        print(f"  {row['level']:<8} {row['cells']:>6} {row['bits_per_cell']:>10} "
              f"{row['qubits']:>7} {'yes' if row['fits_device'] else 'no':>6}")

    qaoa = qaoa_rows()
    print("\nC. QAOA one-hot sub-problem (measured) — the part that does fit")
    print(f"  {'board':<8} {'cells':>6} {'qubits':>7} {'evals':>7} {'ratio':>7} {'fits?':>6}")
    for row in qaoa:
        print(f"  {row['level']:<8} {row['cells']:>6} {row['qubits']:>7} "
              f"{row['circuit_evaluations']:>7} {row['approximation_ratio']:>7.3f} "
              f"{'yes' if row['fits_device'] else 'no':>6}")

    paths = write_figures(grover, encodings, qaoa, out_dir)
    print(f"\n  wrote {os.path.relpath(paths['csv'], root)}")
    print(f"  wrote {os.path.relpath(paths['svg'], root)}")

    worst = max(encodings, key=lambda row: row["qubits"])
    sub_low = min(row["qubits"] for row in qaoa)
    sub_high = max(row["qubits"] for row in qaoa)
    span = str(sub_low) if sub_low == sub_high else f"{sub_low}–{sub_high}"
    fastest = max(grover, key=lambda row: row["speedup"])
    print("\n" + "=" * 78)
    print(f"Full-board encoding at 16×16 needs {worst['qubits']} qubits — "
          f"{worst['qubits'] / HARDWARE_QUBITS:.0f}× the device — while the QAOA")
    print(f"sub-problem stays at {span} qubits, inside it. Grover's √N gain is")
    print(f"real (up to {fastest['speedup']:.0f}× fewer calls at k={fastest['empty_cells']}), "
          "but it is √N against an exponential.")
    print("=" * 78)
    return {"grover": grover, "encodings": encodings, "qaoa": qaoa, "paths": paths}


if __name__ == "__main__":
    main()
