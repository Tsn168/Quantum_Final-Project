# benchmarks/cost.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The two cost comparisons the results screen shows, as pure functions so
# they are testable without Qiskit or a server.
#
# 1. Grover: √N vs N
#    Brute force over the search space needs N boards; Grover needs about
#    (π/4)·√N oracle calls. The metric the game reports (`search_cost`) is
#    the *number of searches*: N for brute force, the Grover iteration
#    count for the quantum player. The speedup is therefore N / iterations,
#    which grows with N — that is the whole claim, stated as a number.
#
# 2. QAOA approximation ratio
#    QAOA never returns "the solution"; it returns a distribution. The
#    ratio says how good that distribution is on the cost Hamiltonian:
#        r = (<C>worst − <C>observed) / (<C>worst − <C>optimum)
#    r = 1 means all probability on zero-cost (valid) sub-assignments,
#    r = 0 means no better than distributing mass uniformly. The ratio is
#    compared against the classical solver's own search cost so a Hard
#    result can say "the quantum optimizer's distribution scores 0.87,
#    and the classical solver needed K checks to reach a perfect board".
#
# Everything here returns JSON-ready dicts; the payload builders at the
# bottom match the field names docs/api-contract.md already uses.

from __future__ import annotations

import math
from dataclasses import dataclass


# ── 1. Grover search cost ────────────────────────────────────────────────────

def grover_iterations(empty_cells: int, board_size: int = 4) -> int:
    """(π/4)·√N Grover iterations, floored to at least 1 (N = size^cells)."""
    states = board_size ** empty_cells
    return max(1, math.floor((math.pi / 4) * math.sqrt(states)))


@dataclass(frozen=True)
class GroverCost:
    board_size: int
    empty_cells: int
    search_space: int
    brute_force_searches: int
    quantum_searches: int

    @property
    def speedup(self) -> float:
        return self.brute_force_searches / self.quantum_searches

    def as_dict(self) -> dict:
        return {
            "metric": "oracle_calls",
            "board_size": self.board_size,
            "empty_cells": self.empty_cells,
            "search_space": self.search_space,
            "brute_force_searches": self.brute_force_searches,
            "quantum_searches": self.quantum_searches,
            "speedup": round(self.speedup, 2),
            "formula": "classical N vs Grover (π/4)·√N",
        }


def grover_cost(empty_cells: int, board_size: int = 4) -> GroverCost:
    states = board_size ** empty_cells
    return GroverCost(
        board_size=board_size,
        empty_cells=empty_cells,
        search_space=states,
        brute_force_searches=states,
        quantum_searches=grover_iterations(empty_cells, board_size),
    )


def grover_payload(quantum_result: dict, empty_cells: int, board_size: int = 4) -> dict:
    """
    The results-screen block for an Easy race.

    Combines the *theoretical* comparison (N vs √N for this search space)
    with the *measured* cost the solver actually reported, so the screen can
    show both without conflating them.

    With `empty_cells == 0` the race has not produced a search space yet
    (no `/solve` call, or the solver did not report its cells). The numbers
    are still returned but no headline is built — a "1 vs 1, 1.0×" claim
    would be meaningless.
    """
    cost = grover_cost(empty_cells, board_size)
    measured = (quantum_result or {}).get("search_cost", {}).get("value")
    payload = cost.as_dict()
    payload.update({
        "algorithm": "grover",
        "measured_searches": measured,
        "measured_matches_theory": (
            measured is not None and int(measured) == cost.quantum_searches
        ),
    })
    if empty_cells > 0:
        payload["headline"] = (
            f"Grover needed {cost.quantum_searches} oracle "
            f"{'call' if cost.quantum_searches == 1 else 'calls'} for "
            f"{cost.search_space} possible boards; brute force needs "
            f"{cost.brute_force_searches}. That is {cost.speedup:.1f}× fewer searches."
        )
    else:
        payload["headline"] = "Grover has not searched this board yet."
    return payload


# ── 2. QAOA approximation ratio ─────────────────────────────────────────────

def approximation_ratio(cost_table, probabilities=None, observed_cost=None) -> float:
    """
    Ratio of QAOA's expected cost against the best and worst possible costs.

    Pass either a distribution (`probabilities`) or an already-averaged
    `observed_cost`. 1 = optimal distribution, 0 = worst possible.
    """
    low = float(min(cost_table))
    high = float(max(cost_table))
    if high - low < 1e-9:
        return 1.0
    if observed_cost is None:
        observed_cost = float(sum(p * c for p, c in zip(probabilities, cost_table)))
    return max(0.0, min(1.0, (high - observed_cost) / (high - low)))


def qaoa_payload(quantum_result: dict, classical_result: dict,
                 optimal_cost: float | None = None) -> dict:
    """
    The results-screen block for a Hard race.

    `quantum_result` is a SolverResult. The approximation ratio it carries
    is QAOA's own quality score; the classical solver's `checks` is how
    much search *it* needed. Reporting both, side by side, is the honest
    comparison: QAOA is an optimizer whose output is approximate, and the
    ratio is what says how approximate.
    """
    quantum = quantum_result or {}
    classical = classical_result or {}
    q = quantum.get("quantum") or {}

    ratio = quantum.get("approximation_ratio", q.get("approximation_ratio"))
    feasible = quantum.get("feasible_probability")
    evaluations = (quantum.get("search_cost") or {}).get("value")
    checks = (classical.get("search_cost") or {}).get("value")

    payload = {
        "algorithm": "qaoa",
        "mode": q.get("mode", "ideal"),
        "approximation_ratio": None if ratio is None else round(float(ratio), 3),
        "feasible_probability": None if feasible is None else round(float(feasible), 3),
        "circuit_evaluations": evaluations,
        "sub_cells": quantum.get("sub_cells"),
        "sub_values": quantum.get("sub_values"),
        "classical_checks": checks,
        "optimal_cost": optimal_cost,
        "quantum_found_the_answer": bool(quantum.get("correct")),
        "classical_found_the_answer": bool(classical.get("correct")),
    }
    if ratio is not None and checks is not None:
        payload["headline"] = (
            f"QAOA's distribution scored {float(ratio):.2f} of the best possible "
            f"after {evaluations} circuit evaluations; the classical solver needed "
            f"{checks} rule checks to complete a board. QAOA's output is an "
            f"optimizer's approximation, not a proof."
        )
    return payload


def results_screen_payload(level: str, results: dict) -> dict:
    """
    One dict with both comparison blocks, keyed for the results screen.

    `results` is GET /game/{id}/results: {level, human, classical, quantum}.
    The Grover block needs the empty-cell count of the board's search space,
    which the solver reports (`searched_cells` for the game's capped search);
    the QAOA block needs the cost Hamiltonian's optimal cost, which the
    solver reports as `optimal_cost`.
    """
    quantum = results.get("quantum") or {}
    classical = results.get("classical") or {}
    if level == "easy":
        q = quantum.get("quantum") or {}
        searched = q.get("searched_cells")
        empty_cells = len(searched) if searched else 0
        return {
            "level": "easy",
            "grover": grover_payload(quantum, empty_cells, board_size=4),
            "classical": {
                "metric": (classical.get("search_cost") or {}).get("metric"),
                "value": (classical.get("search_cost") or {}).get("value"),
                "correct": bool(classical.get("correct")),
            },
        }
    return {
        "level": "hard",
        "qaoa": qaoa_payload(quantum, classical, quantum.get("optimal_cost")),
        "classical": {
            "metric": (classical.get("search_cost") or {}).get("metric"),
            "value": (classical.get("search_cost") or {}).get("value"),
            "correct": bool(classical.get("correct")),
        },
    }
