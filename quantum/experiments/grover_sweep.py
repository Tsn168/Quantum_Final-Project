# experiments/grover_sweep.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The qubit wall, measured: one Grover circuit per number of searched empty
# cells, at fixed blank placements so the report's qubit table and the sweep
# cannot drift apart.
#
# Under the full-board encoding a circuit costs 2k data qubits plus the
# oracle's ancilla and one phase qubit, so the sizes measured are:
#
#   k = 1..4    4, 7, 10, 13 qubits — cheap enough to simulate
#   k = 6, 8    24, 39 qubits — built and counted, not simulated
#   k = 12      69 qubits — the first size past the 63-qubit cap
#
# What is measured, and why not more:
#
#   build    qubits and depth for every k. Cheap, and it is the whole point of
#            the figure: the wall is a qubit count, not a runtime.
#   ideal    P(correct board) on Aer with no noise model, k = 1..4. Past that
#            the circuit is deep enough that even the ideal run does not finish
#            on a laptop, so the row is built and counted only.
#   noisy    Aer + the FakeKolkata calibration, k = 1..3. Noisy sampling at
#            k = 3 takes about 20 s; at k = 4 it takes about a minute, so noisy
#            stops after k = 3.
#   zne      Mitiq fold_global at 1/3/5 and exponential extrapolation to scale
#            0, k = 1..2. The folded k = 3 circuits take minutes, so ZNE stops a
#            size earlier than the plain noisy run.
#   k = 12   the circuit is built and measured (69 qubits) but not simulated:
#            above Aer's 63-qubit cap. Building it is what proves the cap is
#            crossed.
#
# Output: docs/figures/grover-sweep.json — benchmarks/figures.py draws the
# report figure from this file, so no number is retyped by hand.
#
# Usage (from the quantum/ directory):
#   ../.venv/bin/python -m experiments.grover_sweep

from __future__ import annotations

import argparse
import json
import math
import os
import time

from mitiq import zne

from grover import build_grover_circuit

from . import noise
from .ideal import grover_quality
from .mitigated import _mitiq_exponential
from .problems import GROVER_SOLUTION

OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "docs", "figures", "grover-sweep.json")

# The blank sequence the sweep uses. Fixed, so a re-run reproduces the table
# rather than approximating it. It starts with the four cells the report's
# old qubit table used and continues in reading order, because under the
# full-board encoding the 63-qubit cap is not reached until twelve blanks.
BLANK_SEQUENCE = [(0, 1), (1, 2), (2, 0), (3, 3)] + [
    (row, col) for row in range(4) for col in range(4)
    if (row, col) not in [(0, 1), (1, 2), (2, 0), (3, 3)]
]

SCALE_FACTORS = (1.0, 3.0, 5.0)
# In the full-board encoding a circuit costs 2k data + ancilla + 1 phase:
# k = 1..4 are 4/7/10/13 qubits, and the 63-qubit cap is crossed at k = 12
# (69 qubits). Ideal simulation is cheap to k = 4 and stalls at k = 5;
# noisy sampling at k = 3 takes about 20 s, and the folded ZNE circuits at
# k = 3 would take minutes, so noisy stops at k = 3 and ZNE at k = 2.
IDEAL_MAX_K = 4
NOISY_MAX_K = 3
ZNE_MAX_K = 2
AER_QUBIT_CAP = 63       # Aer MPS refuses more data + ancilla qubits
DEFAULT_K = [1, 2, 3, 4, 6, 8, 12]


def board_with_blanks(k: int):
    board = [row[:] for row in GROVER_SOLUTION]
    for row, col in BLANK_SEQUENCE[:k]:
        board[row][col] = 0
    return board


def run_k(k: int, device, shots: int, seed: int = 11) -> dict:
    circuit, _ = build_grover_circuit(board_with_blanks(k))
    row = {
        "empty_cells": k,
        "qubits": circuit.num_qubits,
        "circuit_depth": circuit.depth(),
        "search_space": 4 ** k,
        "oracle_calls": max(1, math.floor((math.pi / 4) * math.sqrt(4 ** k))),
        "shots": shots,
        "above_cap": circuit.num_qubits > AER_QUBIT_CAP,
        "blanks": [list(cell) for cell in BLANK_SEQUENCE[:k]],
        "ideal": None,
        "noisy": None,
        "mitigated": None,
        "recovery": None,
        "depth_by_scale": None,
    }
    if row["above_cap"]:
        return row

    if k > IDEAL_MAX_K:
        # Built and counted, but not simulated: past k = 4 the circuit is deep
        # enough that even the ideal simulation does not finish on a laptop.
        return row

    started = time.perf_counter()
    row["ideal"] = grover_quality(noise.counts_of(
        device, circuit, scale=0.0, shots=shots, seed=seed),
        board=board_with_blanks(k))
    row["ideal_seconds"] = round(time.perf_counter() - started, 2)

    if k <= NOISY_MAX_K:
        started = time.perf_counter()
        row["noisy"] = grover_quality(noise.counts_of(
            device, circuit, scale=1.0, shots=shots, seed=seed),
            board=board_with_blanks(k))
        row["noisy_seconds"] = round(time.perf_counter() - started, 2)

    if k <= ZNE_MAX_K:
        flat = noise.flatten(circuit)
        values, depths = [], []
        for scale in SCALE_FACTORS:
            folded = zne.scaling.fold_global(flat, scale)
            values.append(grover_quality(noise.counts_of(
                device, folded, scale=1.0, shots=shots, seed=seed),
                board=board_with_blanks(k))["p_correct"])
            depths.append(folded.depth())
        row["depth_by_scale"] = depths
        row["zne_values"] = values
        row["mitigated"] = _mitiq_exponential(SCALE_FACTORS, values)
        gap = row["ideal"]["p_correct"] - row["noisy"]["p_correct"]
        row["recovery"] = (row["mitigated"] - row["noisy"]["p_correct"]) / gap if gap else None
    return row


def main(argv=None) -> dict:
    parser = argparse.ArgumentParser(description="Grover size sweep: ideal, noisy, ZNE")
    parser.add_argument("--shots", type=int, default=1024)
    parser.add_argument("--k", type=int, nargs="+", default=DEFAULT_K)
    parser.add_argument("--out", default=OUT_PATH)
    args = parser.parse_args(argv)

    device = noise.kolkata_device()
    print("=" * 74)
    print("GROVER SWEEP — the qubit wall, measured")
    print("=" * 74)
    print(f"  device: {device.summary()}")

    rows = []
    for k in args.k:
        print(f"\n  k={k} …", flush=True)
        row = run_k(k, device, args.shots)
        print(f"    {row['qubits']}q depth {row['circuit_depth']} "
              f"({row['oracle_calls']} oracle calls for {row['search_space']} boards)")
        if row["above_cap"]:
            print(f"    above the {AER_QUBIT_CAP}-qubit cap — built, not simulated")
        elif row["ideal"] is None:
            print("    built, not simulated (too deep for a laptop ideal run)")
        else:
            print(f"    ideal  P(correct) {row['ideal']['p_correct']:.3f}  "
                  f"top {row['ideal']['top_share']:.3f}  "
                  f"{row['ideal']['distinct_outcomes']} outcomes  "
                  f"{row['ideal_seconds']}s")
        if row["noisy"] is not None:
            print(f"    noisy  P(correct) {row['noisy']['p_correct']:.3f}  "
                  f"top {row['noisy']['top_share']:.3f}  "
                  f"{row['noisy']['distinct_outcomes']} outcomes  "
                  f"{row['noisy_seconds']}s")
        if row["mitigated"] is not None:
            print(f"    zne    P(correct) {row['mitigated']:.3f}  "
                  f"recovery {row['recovery'] * 100:.0f}%  "
                  f"depths {row['depth_by_scale']}")
        elif row["noisy"] is not None:
            print("    zne    not run (folded circuits at this depth do not finish)")
        elif row["ideal"] is not None and not row["above_cap"]:
            print("    noisy  not run (noisy sampling at this depth does not finish)")
        rows.append(row)

    report = {"device": device.summary(), "shots": args.shots,
              "aer_qubit_cap": AER_QUBIT_CAP,
              "scale_factors": list(SCALE_FACTORS), "rows": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as handle:
        json.dump(report, handle, indent=2)
    print(f"\n  wrote {os.path.relpath(args.out)}")
    return report


if __name__ == "__main__":
    main()
