# experiments/ideal.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Experiment 1 — Ideal baseline.
#
# Qiskit Aer with no noise model. This is the reference every later
# experiment is measured against: if the ideal run is not near-perfect, the
# noise results say nothing about noise.
#
# Grover (Easy, 4×4, 1 blank)
#   quality = P(the measured bitstring decodes to the true board)
#   cost    = oracle calls (√N for N = 4 states → 1 iteration)
#
# QAOA (Hard, 9×9 sub-problems, several generated puzzles)
#   quality = approximation ratio, P(feasible), P(the true sub-assignment)
#   cost    = circuit evaluations COBYLA needed
#
# The Grover circuit is sampled (it is a real search circuit). The QAOA
# circuit is checked two ways: the exact distribution `optimize` produced
# (no sampling noise) and Aer shots from the same ansatz, which must agree
# with it — that agreement is the proof the circuit really implements the
# objective being optimized, not some other circuit.
#
# Usage:  python -m experiments.ideal   (from the quantum/ directory)

from __future__ import annotations

import math

from grover import build_grover_circuit, decode_blanks

from . import noise
from .problems import (GROVER_PUZZLE, GROVER_SOLUTION, qaoa_suite,
                       quality_from_counts, top_state)


def grover_circuit():
    """The Easy circuit plus the metadata the report prints."""
    circuit, empty_qubits = build_grover_circuit(GROVER_PUZZLE)
    blanks = sum(1 for row in GROVER_PUZZLE for value in row if value == 0)
    return {
        "circuit": circuit,
        "qubits": circuit.num_qubits,
        "depth": circuit.depth(),
        "search_space": 4 ** blanks,
        "iterations": max(1, math.floor((math.pi / 4) * math.sqrt(4 ** blanks))),
        "empty_qubits": len(empty_qubits),
    }


def grover_quality(counts: dict, board=None) -> dict:
    """
    P(the measured bitstring decodes to a valid completion of `board`).

    `board` defaults to the fixed Easy puzzle, which is what the ideal and
    noisy experiments run. The size sweep builds its own boards with a
    different blank placement, and decoding those against the wrong board
    marks every shot wrong, so it passes its board in.
    """
    board = GROVER_PUZZLE if board is None else board
    total = sum(counts.values())
    correct_shots = sum(
        shots for bits, shots in counts.items()
        if decode_blanks(board, bits) == GROVER_SOLUTION)
    bitstring, _ = top_state(counts)
    decoded = decode_blanks(board, bitstring) if bitstring else None
    return {
        "p_correct": correct_shots / total if total else 0.0,
        "top_bitstring": bitstring,
        "top_board_correct": decoded == GROVER_SOLUTION,
        "top_share": (counts.get(bitstring, 0) / total) if total else 0.0,
        "distinct_outcomes": len(counts),
    }


def run_grover(shots: int = 2048, seed: int = 7, device=None, scale: float = 0.0) -> dict:
    device = device or noise.kolkata_device()
    info = grover_circuit()
    counts = noise.counts_of(device, info["circuit"], scale=scale, shots=shots, seed=seed)
    quality = grover_quality(counts)
    return {
        "experiment": "1-ideal" if scale == 0 else "2-noisy",
        "algorithm": "grover",
        "level": "easy",
        "mode": "ideal" if scale == 0 else "noisy",
        "qubits": info["qubits"],
        "circuit_depth": info["depth"],
        "search_space": info["search_space"],
        "oracle_calls": info["iterations"],
        "shots": shots,
        **quality,
    }


def qaoa_measured_circuit(instance):
    """The decomposed ansatz: same unitary, but real gates that can be sampled."""
    from qaoa import build_ansatz_decomposed

    return build_ansatz_decomposed(
        instance["sub"], instance["size"], instance["gammas"], instance["betas"])


def run_qaoa_instance(instance, shots: int = 2048, seed: int = 7,
                      device=None, scale: float = 0.0) -> dict:
    device = device or noise.kolkata_device()
    circuit = qaoa_measured_circuit(instance)
    counts = noise.counts_of(device, circuit, scale=scale, shots=shots,
                             method="statevector", seed=seed)
    quality = quality_from_counts(counts, instance["cost"])
    bitstring, _ = top_state(counts)
    true_index = instance["hamiltonian"].encode(instance["answer_digits"])
    total = sum(counts.values()) or 1
    return {
        "experiment": "1-ideal" if scale == 0 else "2-noisy",
        "algorithm": "qaoa",
        "level": "hard",
        "mode": "ideal" if scale == 0 else "noisy",
        "qubits": instance["n_qubits"],
        "circuit_depth": circuit.depth(),
        "circuit_evaluations": instance["evaluations"],
        "p": instance["p"],
        "shots": shots,
        "sub_cells": instance["hamiltonian"].cells,
        "sub_digits": instance["answer_digits"],
        "top_bitstring": bitstring,
        "top_is_true_answer": int(bitstring, 2) == true_index if bitstring else False,
        "p_true_answer": counts.get(format(true_index, f"0{instance['n_qubits']}b"), 0) / total,
        "exact": instance["exact"],
        **quality,
    }


def run_qaoa(instances, shots: int = 2048, seed: int = 7, device=None,
             scale: float = 0.0) -> list[dict]:
    device = device or noise.kolkata_device()
    return [run_qaoa_instance(instance, shots=shots, seed=seed + index,
                              device=device, scale=scale)
            for index, instance in enumerate(instances)]


def _mean(rows, key):
    values = [row[key] for row in rows if row.get(key) is not None]
    return sum(values) / len(values) if values else 0.0


def main(shots: int = 2048, instances: int = 4, suite=None) -> dict:
    device = noise.kolkata_device()
    print("=" * 74)
    print("EXPERIMENT 1 — Ideal baseline (Qiskit Aer, no noise model)")
    print("=" * 74)

    suite = suite if suite is not None else qaoa_suite(instances)
    grover = run_grover(shots=shots, device=device)
    print(f"\nGrover — Easy 4×4, 1 blank ({grover['qubits']} qubits, "
          f"depth {grover['circuit_depth']})")
    print(f"  search space N={grover['search_space']}  "
          f"oracle calls={grover['oracle_calls']} (√N)")
    print(f"  P(correct board)={grover['p_correct']:.3f}  "
          f"top bitstring {grover['top_bitstring']} "
          f"({'correct' if grover['top_board_correct'] else 'wrong'}, "
          f"{grover['top_share'] * 100:.1f}% of shots)")

    qaoa = run_qaoa(suite, shots=shots, device=device)
    print(f"\nQAOA — Hard 9×9 sub-problems, p={suite[0]['p']}, "
          f"{instances} generated puzzles")
    for row, instance in zip(qaoa, suite):
        exact = instance["exact"]
        bit_agreement = abs(row["approximation_ratio"] - exact["approximation_ratio"])
        print(f"  seed {instance['seed']}: {row['qubits']}q depth {row['circuit_depth']} "
              f"cells {row['sub_cells']} → {row['sub_digits']}")
        print(f"    exact  ratio {exact['approximation_ratio']:.3f}  "
              f"P(feasible) {exact['feasible_probability']:.3f}")
        print(f"    shots  ratio {row['approximation_ratio']:.3f}  "
              f"P(feasible) {row['feasible_probability']:.3f}  "
              f"(circuit−exact {bit_agreement:+.3f})")
    print(f"\n  mean exact ratio       {_mean([i['exact'] for i in suite], 'approximation_ratio'):.3f}")
    print(f"  mean exact P(feasible) {_mean([i['exact'] for i in suite], 'feasible_probability'):.3f}")
    print(f"  mean P(true answer)    {_mean(qaoa, 'p_true_answer'):.3f}")
    print(f"  mean circuit evaluations {_mean(qaoa, 'circuit_evaluations'):.0f}")

    print("\n" + "=" * 74)
    print("Baseline recorded. Experiments 2 and 3 compare against these numbers.")
    print("=" * 74)
    return {"grover": grover, "qaoa": qaoa, "instances": [
        {key: value for key, value in instance.items()
         if key in ("seed", "n_qubits", "sub", "answer_digits", "exact", "evaluations")}
        for instance in suite
    ]}


if __name__ == "__main__":
    main()
