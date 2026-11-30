# benchmarks/harness.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The benchmark harness: run the three players on the same freshly generated
# puzzles and record, per run, the three things the project compares them on.
#
#   time            wall-clock ms from the shared race start
#   correctness     did the player produce the unique valid solution
#   search cost     rule checks (classical) / oracle calls (Grover) /
#                   circuit evaluations (QAOA)
#
# The players are the *real* modules the game calls:
#
#   classical  backend.classical_ml.solve(givens)          (Nike)
#   quantum    quantum/grover.py or quantum/qaoa.py        (Somnang + Rayu)
#
# They run in-process here, which is right for a benchmark: the game's
# subprocess timeout exists to protect a live race, not to measure cost.
# The human player has no automated solver, so `simulate_human` stands in
# with the puzzle's own solution at a stated typing speed — labelled
# "simulated" in every table so it is never mistaken for a measurement.
#
# Output: a JSON report (benchmarks/reports/<name>.json) and a printed
# table. Every number in the JSON is either measured or its derivation is
# recorded next to it (the two cost comparisons come from benchmarks/cost.py,
# whose formulas are in that module's comments).
#
# Usage (from the repository root):
#   python -m benchmarks.harness --easy 5 --hard 5 --out benchmarks/reports/run.json

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (REPO_ROOT, os.path.join(REPO_ROOT, "quantum")):
    if path not in sys.path:
        sys.path.insert(0, path)

from benchmarks import cost as cost_models                # noqa: E402

LEVELS = {
    "easy": {"size": 4, "algorithm": "grover"},
    "hard": {"size": 9, "algorithm": "qaoa"},
}

# The game's own caps, mirrored so the benchmark measures what the game runs.
GROVER_MAX_BLANKS = int(os.getenv("QUSUD_GROVER_MAX_BLANKS", "3"))
HUMAN_MS_PER_CELL = 1800      # a plausible typing pace, stated not measured


# ── Players ──────────────────────────────────────────────────────────────────

def run_classical(givens):
    from backend.classical_ml import solve

    started = time.perf_counter()
    raw = solve(givens)
    return {
        "player": "classical",
        "algorithm": "ml",
        "solution": raw["solution"],
        "correct": False,  # set against the answer by `run_one`
        "time_ms": (time.perf_counter() - started) * 1000.0,
        "search_cost": {"metric": "checks", "value": raw["checks_used"]},
        "quantum": None,
    }


def run_grover(givens):
    from grover import run as grover_run

    started = time.perf_counter()
    raw = grover_run(givens, max_cells=GROVER_MAX_BLANKS)
    return {
        "player": "quantum",
        "algorithm": "grover",
        "status": raw.get("status", "done"),
        "reason": raw.get("reason"),
        "solution": raw.get("solution"),
        "time_ms": (time.perf_counter() - started) * 1000.0,
        "search_cost": {"metric": "oracle_calls", "value": raw.get("oracle_calls", 0)},
        "qubits": raw.get("qubits"),
        "circuit_depth": raw.get("circuit_depth"),
        "searched_cells": raw.get("sub_cells"),
        "quantum": raw.get("quantum"),
    }


def run_qaoa(givens):
    from qaoa import run as qaoa_run

    started = time.perf_counter()
    raw = qaoa_run(givens)
    return {
        "player": "quantum",
        "algorithm": "qaoa",
        "status": raw.get("status", "done"),
        "reason": raw.get("reason"),
        "solution": raw.get("solution"),
        "time_ms": (time.perf_counter() - started) * 1000.0,
        "search_cost": {"metric": "circuit_evaluations",
                        "value": raw.get("circuit_evaluations", 0)},
        "qubits": raw.get("qubits"),
        "circuit_depth": raw.get("circuit_depth"),
        "sub_cells": raw.get("sub_cells"),
        "sub_values": raw.get("sub_values"),
        "approximation_ratio": raw.get("approximation_ratio"),
        "feasible_probability": raw.get("feasible_probability"),
        "optimal_cost": raw.get("optimal_cost"),
        "cost_history": raw.get("cost_history"),
        "quantum": raw.get("quantum"),
    }


QUANTUM_RUNNERS = {"grover": run_grover, "qaoa": run_qaoa}


def simulate_human(givens, ms_per_cell=HUMAN_MS_PER_CELL):
    """A stand-in human who types the answer at `ms_per_cell` per cell."""
    blanks = sum(1 for row in givens for value in row if value == 0)
    return {"player": "human", "algorithm": "by hand", "simulated": True,
            "time_ms": float(blanks * ms_per_cell)}


def correct_against(result, answer, level):
    """Correctness as the game defines it: the player's board equals the answer."""
    solution = result.get("solution")
    if solution is None:
        return False
    return solution == answer


# ── One run ──────────────────────────────────────────────────────────────────

def run_one(level: str, puzzle: dict, seed: int | None = None) -> dict:
    givens, answer = puzzle["givens"], puzzle["solution"]
    algorithm = LEVELS[level]["algorithm"]

    classical = run_classical(givens)
    quantum = QUANTUM_RUNNERS[algorithm](givens)
    human = simulate_human(givens)

    classical["correct"] = correct_against(classical, answer, level)
    quantum["correct"] = correct_against(quantum, answer, level)

    record = {
        "level": level,
        "seed": seed,
        "givens": givens,
        "players": {"human": human, "classical": classical, "quantum": quantum},
    }
    record["comparison"] = compare(level, record, answer)
    return record


def compare(level: str, record: dict, answer) -> dict:
    """The three-axis comparison plus the two cost-model payloads."""
    players = record["players"]
    quantum, classical = players["quantum"], players["classical"]

    comparison = {
        "time_ms": {name: player.get("time_ms") for name, player in players.items()},
        "correct": {name: bool(player.get("correct"))
                    for name, player in players.items() if name != "human"},
        "search_cost": {name: (player.get("search_cost") or {}).get("value")
                        for name, player in players.items() if name != "human"},
    }

    if level == "easy":
        searched = quantum.get("searched_cells") or []
        comparison["grover"] = cost_models.grover_payload(
            {"search_cost": quantum["search_cost"]}, len(searched), 4)
    else:
        comparison["qaoa"] = cost_models.qaoa_payload(
            quantum, classical, quantum.get("optimal_cost"))
    return comparison


# ── A suite ──────────────────────────────────────────────────────────────────

def run_suite(level: str, count: int, seed: int = 0) -> dict:
    from backend.puzzle_generator import generate_puzzle

    import random
    random.seed(seed)
    runs = []
    for index in range(count):
        puzzle = generate_puzzle(level)
        runs.append(run_one(level, puzzle, seed=seed + index))
        print(f"  {level} run {index + 1}/{count}: "
              f"classical {_ms(runs[-1]['players']['classical']['time_ms'])}, "
              f"quantum {_ms(runs[-1]['players']['quantum']['time_ms'])}, "
              f"correct={runs[-1]['comparison']['correct']}")
    return {"level": level, "count": count, "seed": seed, "runs": runs,
            "summary": summarize(runs)}


def summarize(runs: list[dict]) -> dict:
    """Mean/median per metric, split by player."""
    if not runs:
        return {}
    summary = {}
    for player in ("classical", "quantum"):
        records = [run["players"][player] for run in runs]
        times = [record["time_ms"] for record in records]
        costs = [(record.get("search_cost") or {}).get("value") or 0 for record in records]
        summary[player] = {
            "correct_rate": sum(1 for record in records if record.get("correct")) / len(records),
            "time_ms_mean": statistics.mean(times),
            "time_ms_median": statistics.median(times),
            "search_cost_mean": statistics.mean(costs),
            "search_cost_total": sum(costs),
        }
    return summary


def _ms(value: float) -> str:
    """Milliseconds with enough precision to show sub-millisecond classical runs."""
    return f"{value:.2f}ms" if value < 10 else f"{value:.0f}ms"


def print_report(report: dict) -> None:
    print("\n" + "=" * 78)
    print(f"BENCHMARK — {report['level']} × {report['count']} fresh puzzles")
    print("=" * 78)
    summary = report["summary"]
    header = f"  {'player':<12} {'correct':>8} {'time mean':>11} {'time median':>12} {'cost mean':>10}"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for player, row in summary.items():
        print(f"  {player:<12} {row['correct_rate'] * 100:>7.0f}% "
              f"{_ms(row['time_ms_mean']):>11} {_ms(row['time_ms_median']):>12} "
              f"{row['search_cost_mean']:>10.1f}")

    if report["level"] == "easy":
        grover = [run["comparison"]["grover"] for run in report["runs"]]
        print(f"\n  Grover cost model: "
              f"{grover[0]['quantum_searches']} oracle calls vs "
              f"{grover[0]['brute_force_searches']} brute-force boards "
              f"({grover[0]['speedup']}× fewer) for {grover[0]['empty_cells']} searched cells")
    else:
        qaoa = [run["comparison"]["qaoa"] for run in report["runs"]]
        ratios = [row["approximation_ratio"] for row in qaoa if row["approximation_ratio"] is not None]
        if ratios:
            print(f"\n  QAOA approximation ratio: mean {statistics.mean(ratios):.3f} "
                  f"over {len(ratios)} runs")
        solved = sum(1 for run in report["runs"]
                     if run["players"]["quantum"].get("correct"))
        print(f"  QAOA found the full answer in {solved}/{len(report['runs'])} runs")


def main(argv=None) -> dict:
    parser = argparse.ArgumentParser(description="Benchmark the three QuSud players.")
    parser.add_argument("--easy", type=int, default=3, help="Easy puzzles to run")
    parser.add_argument("--hard", type=int, default=3, help="Hard puzzles to run")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default=os.path.join(REPO_ROOT, "benchmarks",
                                                     "reports", "benchmark.json"))
    parser.add_argument("--skip-easy", action="store_true")
    parser.add_argument("--skip-hard", action="store_true")
    args = parser.parse_args(argv)

    print("QuSud benchmark harness — classical vs quantum on fresh puzzles")
    report = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seed": args.seed,
              "suites": []}
    if not args.skip_easy and args.easy:
        suite = run_suite("easy", args.easy, args.seed)
        print_report(suite)
        report["suites"].append(suite)
    if not args.skip_hard and args.hard:
        suite = run_suite("hard", args.hard, args.seed)
        print_report(suite)
        report["suites"].append(suite)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as handle:
        json.dump(report, handle, indent=2)
    print(f"\n  wrote {os.path.relpath(args.out, REPO_ROOT)}")
    return report


if __name__ == "__main__":
    main()
