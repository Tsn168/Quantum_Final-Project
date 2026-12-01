# experiments/problems.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The fixed problems every experiment runs on, so Experiments 1, 2, 3 and
# the scaling figure all talk about the same circuits and the same metrics.
#
# Grover (Easy): a 4×4 puzzle with ONE empty cell. The search space is 4^1,
#   one Grover iteration, and the circuit is 44 qubits deep 202 — shallow
#   enough that FakeKolkata noise degrades the answer measurably instead of
#   erasing it. The 2-blank circuit is depth ~1100; noise flattens it to a
#   uniform distribution, where "degradation" and "recovery" mean nothing.
#
# QAOA (Hard): generated 9×9 puzzles from Nike's generator, each reduced to
#   the sub-problem `qaoa.select_sub_problem` picks. The experiments run
#   several puzzles and report means, because one instance's feasible mass
#   is a noisy estimate of what QAOA does in general.
#
#   Effort: the game solver optimizes with 120 COBYLA iterations and 2
#   restarts so it answers inside the race's time budget. The experiments
#   are not under that budget, so they use `EXPERIMENT_EFFORT` (400
#   iterations, restsarts 4) and report the difference — a stronger
#   optimizer is the honest reference for "what QAOA can do", and the
#   weaker game setting is the honest reference for "what the player does".

from __future__ import annotations

import random

from qaoa import (DEFAULT_P, RACE_MAXITER, RACE_P, RACE_RESTARTS, build_cost,
                  init_onehot, optimize, select_sub_problem)
from qaoa_hamiltonian import build_hamiltonian

import numpy as np


GROVER_PUZZLE = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 1],
    [4, 1, 2, 0],   # the only empty cell; answer 3
]

GROVER_SOLUTION = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 1],
    [4, 1, 2, 3],
]

# (p, maxiter, restarts) for the experiment suite.
EXPERIMENT_EFFORT = (DEFAULT_P, 400, 4)
# Mirrors the live game's shallow effort (backend/game_engine.py calls
# qaoa.run with the RACE_* constants) so the benchmark measures the real game.
GAME_EFFORT = (RACE_P, RACE_MAXITER, RACE_RESTARTS)


def qaoa_instance(seed: int = 1, max_cells: int = 4, effort=EXPERIMENT_EFFORT) -> dict:
    """
    One Hard puzzle reduced to a QAOA sub-problem with fitted angles.

    `effort` is (p, maxiter, restarts). The returned dict carries everything
    the experiments need: the puzzle, the sub-problem, the cost table, the
    Hamiltonian, the optimized angles, and the exact distribution they imply.
    """
    from backend.puzzle_generator import generate_puzzle

    p, maxiter, restarts = effort
    random.seed(seed)
    puzzle = None
    for _ in range(40):
        candidate = generate_puzzle("hard")
        sub = select_sub_problem(candidate["givens"], max_cells=max_cells)
        if len(sub) >= 2:
            puzzle = candidate
            break
    if puzzle is None:
        raise RuntimeError("could not find a Hard puzzle with a ≥2-cell sub-problem")
    sub = select_sub_problem(puzzle["givens"], max_cells=max_cells)

    size = len(puzzle["givens"])
    hamiltonian = build_hamiltonian(sub, size)
    cost, offsets, n = build_cost(sub, size)
    initial = init_onehot(offsets, n)
    probabilities, evaluations, history, params = optimize(
        cost, n, initial, p, maxiter, restarts, seed)

    gammas, betas = params[:p], params[p:]
    return {
        "seed": seed,
        "puzzle": puzzle,
        "size": size,
        "sub": sub,
        "hamiltonian": hamiltonian,
        "cost": cost,
        "offsets": offsets,
        "n_qubits": n,
        "initial": initial,
        "probabilities": probabilities,
        "evaluations": evaluations,
        "cost_history": history,
        "gammas": list(gammas),
        "betas": list(betas),
        "p": p,
        "answer_digits": [puzzle["solution"][r][c] for r, c in hamiltonian.cells],
        "optimal_cost": float(cost.min()),
        "exact": exact_quality(probabilities, cost),
    }


def qaoa_suite(count: int = 4, first_seed: int = 1, max_cells: int = 4,
               effort=EXPERIMENT_EFFORT) -> list[dict]:
    return [qaoa_instance(first_seed + offset, max_cells, effort)
            for offset in range(count)]


def exact_quality(probabilities, cost) -> dict:
    """Quality of an exact distribution (no shots): ratio, feasible mass, P(true)."""
    low, high = float(cost.min()), float(cost.max())
    expected = float(np.asarray(probabilities) @ cost)
    ratio = 1.0 if high - low < 1e-9 else max(0.0, min(1.0, (high - expected) / (high - low)))
    return {
        "expected_cost": expected,
        "approximation_ratio": ratio,
        "feasible_probability": float(np.asarray(probabilities)[cost <= low + 1e-6].sum()),
    }


def quality_from_counts(counts: dict, cost) -> dict:
    """
    Score a measured distribution against the cost Hamiltonian.

    Returns the three numbers the results screen needs:
      * expected_cost       — <C> of the measured distribution (lower is better)
      * approximation_ratio — 1 at the optimum, 0 at the worst state
      * feasible_probability — share of shots on zero-cost (valid) states
    """
    total = sum(counts.values())
    if not total:
        return {"expected_cost": None, "approximation_ratio": 0.0,
                "feasible_probability": 0.0, "shots": 0}
    low, high = float(cost.min()), float(cost.max())
    expected = 0.0
    feasible = 0
    for bitstring, shots in counts.items():
        index = int(bitstring, 2)
        expected += float(cost[index]) * shots
        if cost[index] <= low + 1e-6:
            feasible += shots
    expected /= total
    ratio = 1.0 if high - low < 1e-9 else max(0.0, min(1.0, (high - expected) / (high - low)))
    return {
        "expected_cost": expected,
        "approximation_ratio": ratio,
        "feasible_probability": feasible / total,
        "shots": total,
    }


def top_state(counts: dict) -> tuple[str, int]:
    """The most frequent measured bitstring and its count."""
    if not counts:
        return "", 0
    bitstring = max(sorted(counts), key=lambda bits: counts[bits])
    return bitstring, counts[bitstring]


def mean_and_spread(values) -> dict:
    """Mean and population std of a metric list, for the multi-instance reports."""
    clean = [float(value) for value in values if value is not None]
    if not clean:
        return {"mean": None, "std": None, "n": 0}
    return {"mean": float(np.mean(clean)), "std": float(np.std(clean)), "n": len(clean)}
