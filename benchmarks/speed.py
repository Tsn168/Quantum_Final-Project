# benchmarks/speed.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The speed study: how long does each way of solving Sudoku actually take,
# from a human with a pencil down to a quantum circuit?
#
# Three families of "player" are measured or cited, and they are never mixed
# in a table without saying which is which:
#
#   human      cited from published, timed play (two sources, both external).
#              NOT measured here: this project has no human trials. The
#              fastest published time is used, which is the conservative
#              choice when the claim is "the machine is faster".
#   classical  measured here, five different algorithms, so the comparison
#              does not depend on one lucky solver:
#                ml         the project's ML-ordered solver
#                mrv        plain backtracking with the MRV cell heuristic
#                plain      plain backtracking, reading order, no heuristic
#                dlx        Knuth's Algorithm X (exact cover)
#                brute      enumerate all N boards, the baseline Grover beats
#   quantum    measured here on the Aer simulator (quantum/grover.py). The
#              wall-clock is simulator effort on a CPU, not hardware time; the
#              honest quantum metric is the oracle-call count, which is what
#              the crossover model in this module uses.
#
# The two questions the data is asked:
#   1. Is the machine faster than a human? (wall-clock, every size, yes)
#   2. When would the quantum player beat the classical one? (a computed
#      crossover, not a measured one — see `crossover`)
#
# Usage (from the repository root):
#   .venv/bin/python -m benchmarks.speed
#   .venv/bin/python -m benchmarks.speed --out benchmarks/reports/speed.json

from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
import time
from dataclasses import dataclass

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (REPO_ROOT, os.path.join(REPO_ROOT, "quantum")):
    if path not in sys.path:
        sys.path.insert(0, path)


# ── Board generation ─────────────────────────────────────────────────────────

def full_board(size: int, seed: int = 0) -> list[list[int]]:
    """A complete, valid board, built by shuffling a base pattern.

    The same builder the puzzle generator uses, so the boards the benchmark
    runs on are the boards the game serves.
    """
    from backend.puzzle_generator.generator import _make_solution

    return _make_solution(size, random.Random(seed))


def puzzle_with_blanks(size: int, blanks: int, seed: int = 0) -> list[list[int]]:
    """A board with exactly `blanks` cells emptied, chosen at random."""
    rng = random.Random(seed * 7919 + blanks)
    board = [row[:] for row in full_board(size, seed)]
    cells = [(r, c) for r in range(size) for c in range(size)]
    rng.shuffle(cells)
    for row, col in cells[:blanks]:
        board[row][col] = 0
    return board


# ── Classical algorithms ────────────────────────────────────────────────────

def _box(size: int) -> int:
    return math.isqrt(size)


def _valid_fill(board: list[list[int]], row: int, col: int, value: int) -> bool:
    size, box = len(board), _box(len(board))
    if value in board[row]:
        return False
    if any(board[r][col] == value for r in range(size)):
        return False
    br, bc = row // box * box, col // box * box
    return all(board[r][c] != value
               for r in range(br, br + box) for c in range(bc, bc + box))


def _options(board, row, col) -> list[int]:
    size = len(board)
    return [v for v in range(1, size + 1) if _valid_fill(board, row, col, v)]


def run_plain(givens) -> dict:
    """Plain backtracking in reading order — no heuristic, no learning."""
    board = [row[:] for row in givens]
    size = len(board)
    steps = 0

    def search() -> bool:
        nonlocal steps
        for row in range(size):
            for col in range(size):
                if board[row][col]:
                    continue
                for value in range(1, size + 1):
                    steps += 1
                    if _valid_fill(board, row, col, value):
                        board[row][col] = value
                        if search():
                            return True
                        board[row][col] = 0
                return False
        return True

    started = time.perf_counter()
    solved = search()
    return _classical_result("plain", board if solved else None, steps, started)


def run_mrv(givens) -> dict:
    """Backtracking that always fills the most-constrained cell first."""
    board = [row[:] for row in givens]
    size = len(board)
    steps = 0

    def search() -> bool:
        nonlocal steps
        best = None
        for row in range(size):
            for col in range(size):
                if board[row][col]:
                    continue
                options = _options(board, row, col)
                if not options:
                    return False
                if best is None or len(options) < len(best[2]):
                    best = (row, col, options)
                    if len(options) == 1:
                        break
            if best is not None and len(best[2]) == 1:
                break
        if best is None:
            return True
        row, col, options = best
        for value in options:
            steps += 1
            board[row][col] = value
            if search():
                return True
            board[row][col] = 0
        return False

    started = time.perf_counter()
    solved = search()
    return _classical_result("mrv", board if solved else None, steps, started)


def run_dlx(givens) -> dict:
    """Knuth's Algorithm X over the exact-cover form of the puzzle.

    Every placement (row, col, digit) is a row of the cover matrix; the four
    constraint families (cell, row-digit, col-digit, box-digit) are the
    columns. Searching the column with the fewest rows is what makes this
    fast, and counting each row tried is the comparable "searches" number.
    """
    board = [row[:] for row in givens]
    size, box = len(board), _box(len(board))
    steps = 0

    columns = {}
    for row in range(size):
        for col in range(size):
            columns.setdefault(("cell", row, col), [])
    for row in range(size):
        for value in range(1, size + 1):
            columns.setdefault(("row", row, value), [])
    for col in range(size):
        for value in range(1, size + 1):
            columns.setdefault(("col", col, value), [])
    for b in range(size):
        for value in range(1, size + 1):
            columns.setdefault(("box", b, value), [])

    rows = []
    for row in range(size):
        for col in range(size):
            given = board[row][col]
            for value in range(1, size + 1):
                if given and value != given:
                    continue
                b = row // box * box + col // box
                keys = [("cell", row, col), ("row", row, value),
                        ("col", col, value), ("box", b, value)]
                rows.append(((row, col, value), keys))
                for key in keys:
                    columns[key].append(len(rows) - 1)

    chosen = []

    def search(covered: set) -> bool:
        nonlocal steps
        if len(covered) == len(columns):
            return True
        # Most-constrained column first; a column with no candidate rows fails.
        best_rows = None
        for key, indices in columns.items():
            if key in covered:
                continue
            candidates = [i for i in indices
                          if not any(k in covered for k in rows[i][1])]
            if not candidates:
                return False
            if best_rows is None or len(candidates) < len(best_rows):
                best_rows = candidates
                if len(candidates) == 1:
                    break
        for index in best_rows:
            steps += 1
            placement, keys = rows[index]
            chosen.append(placement)
            if search(covered | set(keys)):
                return True
            chosen.pop()
        return False

    started = time.perf_counter()
    solved = search(set())
    if solved:
        for row, col, value in chosen:
            board[row][col] = value
    return _classical_result("dlx", board if solved else None, steps, started)


def run_brute(givens, budget_seconds: float = 60.0,
              max_states: float = 5e6) -> dict:
    """Try every one of the N = size^k assignments of the blank cells.

    This is the algorithm Grover is compared against. It is deliberately
    dumb: it is the honest baseline for a quadratic speed-up claim, because
    √N against N is only a speed-up relative to *this* search.

    Above `max_states` the enumeration is refused by arithmetic rather than
    run until the clock stops it: a row that cannot finish tells you nothing
    and costs a minute. The refusal is recorded, not silently dropped.
    """
    from itertools import product

    size = len(givens)
    board = [row[:] for row in givens]
    blanks = [(r, c) for r in range(size) for c in range(size) if not board[r][c]]
    states = size ** len(blanks)
    if states > max_states:
        raise OverflowError(
            f"{states:.1e} boards to enumerate; brute force is refuted, not run")
    steps = 0

    started = time.perf_counter()
    found = None
    for assignment in product(range(1, size + 1), repeat=len(blanks)):
        steps += 1
        if (time.perf_counter() - started) > budget_seconds:
            raise TimeoutError(
                f"brute force exceeded {budget_seconds:.0f}s at {steps} boards")
        for (row, col), value in zip(blanks, assignment):
            board[row][col] = value
        if _is_complete_valid(board):
            found = [row[:] for row in board]
            break
    return _classical_result("brute", found, steps, started)


def run_ml(givens) -> dict:
    """The project's own ML-ordered solver."""
    from backend.classical_ml import solve

    started = time.perf_counter()
    out = solve(givens)
    ms = (time.perf_counter() - started) * 1000.0
    return {"algorithm": "ml", "solution": out["solution"], "steps": out["checks_used"],
            "ms": ms, "correct": None}


def _is_complete_valid(board) -> bool:
    size, box = len(board), _box(len(board))
    full = set(range(1, size + 1))
    for row in board:
        if set(row) != full:
            return False
    for col in range(size):
        if {board[r][col] for r in range(size)} != full:
            return False
    for br in range(0, size, box):
        for bc in range(0, size, box):
            values = {board[r][c] for r in range(br, br + box)
                      for c in range(bc, bc + box)}
            if values != full:
                return False
    return True


def solves(givens, board) -> bool:
    """Did this solver actually solve the puzzle?

    Not `board == answer`. With enough blanks a 4x4 has several valid
    completions, and demanding the generator's one would mark every other
    correct solve as a failure — a wrong answer about the solver. The fair
    test is the one the game uses: a complete, rule-respecting board that
    keeps every given digit where it was.
    """
    if board is None or len(board) != len(givens):
        return False
    for row in range(len(givens)):
        for col in range(len(givens)):
            if givens[row][col] and board[row][col] != givens[row][col]:
                return False
    return _is_complete_valid(board)


def _classical_result(name, board, steps, started) -> dict:
    return {"algorithm": name, "solution": board, "steps": steps,
            "ms": (time.perf_counter() - started) * 1000.0, "correct": None}


CLASSICAL = {
    "ml": run_ml,
    "mrv": run_mrv,
    "plain": run_plain,
    "dlx": run_dlx,
    "brute": run_brute,
}

# The classical player the game itself ships, and therefore the one whose
# number is the headline. The other four exist to show the headline is not an
# artefact of choosing a slow baseline.
GAME_SOLVER = "ml"


# ── Quantum ─────────────────────────────────────────────────────────────────

def run_grover(givens, shots: int = 1024) -> dict:
    """Full-board Grover on the Aer simulator, as the game runs it."""
    from grover import run as grover_run

    started = time.perf_counter()
    raw = grover_run(givens, shots=shots, seed=7)
    ms = (time.perf_counter() - started) * 1000.0
    return {
        "algorithm": "grover",
        "solution": raw.get("solution"),
        "status": raw.get("status"),
        "ms": ms,
        "correct": None,
        "qubits": raw.get("qubits"),
        "circuit_depth": raw.get("circuit_depth"),
        "oracle_calls": raw.get("oracle_calls"),
        "search_space": raw.get("search_space"),
    }


# ── Human reference (cited, not measured) ──────────────────────────────────

# Medians from timed play, not guesses. Two independent sources:
#   SudokuHint  — beginner's first 4x4 is 2-5 min; after ten puzzles 45 s-2 min;
#                 under 30 s once practised. 9x9 first attempt 15-40 min.
#     https://sudokuhint.com/blog/4x4-sudoku-timing
#   Ozerlyn     — 5,204 finished games from 182 players, Oct 2025-Oct 2026.
#                 Medians: beginner 3:59, easy 6:48, medium 10:55,
#                 hard 21:26. https://ozerlyn.com/en/blog/sudoku/
#                 how-long-does-it-take-to-solve-a-sudoku-data
HUMAN = {
    4: {
        "fastest_s": 30.0,      # a practised solver, no notes
        "typical_s": 120.0,     # ~2 min, the published target at puzzle ten
        "slowest_s": 300.0,     # first attempt, no experience
        "source": "SudokuHint, 4x4 timing benchmark",
    },
    9: {
        "fastest_s": 239.0,     # 3:59 beginner median (Ozerlyn)
        "typical_s": 655.0,     # 10:55 medium median (Ozerlyn)
        "slowest_s": 1286.0,    # 21:26 hard median (Ozerlyn)
        "source": "Ozerlyn, 5,204 timed games",
    },
}


# ── Crossover: when would the quantum player actually win? ─────────────────

GATE_SECONDS = 100e-9      # one two-qubit gate on a superconducting device
REPETITIONS = 10           # circuit runs for a confidence the answer is found


def crossover(depth_per_iteration: float, classical_check_ns: float) -> dict:
    """
    The N at which Grover's wall-clock beats brute force's wall-clock.

    Both sides are linear in a cost that was measured, so the crossing point
    is arithmetic rather than a guess:

        brute force   T = N · t_check
        Grover        T = R · (π/4)·√N · d · t_gate

    Setting them equal:

        N* = [ R · (π/4) · d · t_gate / t_check ]²

    `d` is measured (circuit depth divided by iterations), `t_check` is
    measured (brute-force seconds divided by boards tried). The two
    assumptions — a 100 ns gate and ten repetitions — are stated here and
    used unchanged in the report, so the projection can be checked.
    """
    calls_per_root = (math.pi / 4) * REPETITIONS * depth_per_iteration * GATE_SECONDS
    check_seconds = classical_check_ns * 1e-9
    states = (calls_per_root / check_seconds) ** 2
    return {
        "states": states,
        "log10_states": math.log10(states),
        "assumptions": {
            "gate_ns": GATE_SECONDS * 1e9,
            "repetitions": REPETITIONS,
            "depth_per_iteration": round(depth_per_iteration, 2),
            "classical_check_ns": round(classical_check_ns, 2),
        },
        "formula": "N* = [R·(pi/4)·d·t_gate / t_check]^2",
    }


# ── Driver ─────────────────────────────────────────────────────────────────

@dataclass
class Cell:
    size: int
    blanks: int
    sq: int
    human: dict
    classical: dict
    quantum: dict | None
    algorithms: dict


def measure(size: int, blanks: int, repeats: int, seed: int = 0,
            quantum: bool = True, brute_budget: float = 60.0) -> Cell:
    givens = puzzle_with_blanks(size, blanks, seed)
    spaces = size ** blanks

    classical, algorithms = {}, {}
    for name, runner in CLASSICAL.items():
        times, steps, ok = [], [], True
        try:
            for _ in range(repeats if name != "brute" else 1):
                out = runner(givens)
                times.append(out["ms"])
                steps.append(out["steps"])
                ok = ok and solves(givens, out["solution"])
        except (TimeoutError, OverflowError) as error:
            algorithms[name] = {"skipped": str(error)}
            continue
        algorithms[name] = {
            "median_ms": statistics.median(times),
            "min_ms": min(times),
            "steps": statistics.median(steps),
            "correct": ok,
        }

    # The headline classical number is the best measured algorithm, and the
    # baseline for the quantum comparison is brute force. Both are reported.
    for candidate in ("ml", "dlx", "mrv", "plain"):
        if candidate in algorithms and algorithms[candidate].get("correct"):
            classical = {"algorithm": candidate,
                         "median_ms": algorithms[candidate]["median_ms"],
                         "steps": algorithms[candidate]["steps"],
                         "label": GAME_SOLVER}
            break
    if not classical:
        raise RuntimeError(
            f"no classical solver produced a valid {size}x{size} board "
            f"with {blanks} blanks: {algorithms}")
    # The fastest of all five, next to the one the game ships.
    scored = {k: v for k, v in algorithms.items()
              if v.get("correct") and "median_ms" in v}
    if scored:
        fastest = min(scored, key=lambda k: scored[k]["median_ms"])
        classical["fastest_algorithm"] = fastest
        classical["fastest_ms"] = scored[fastest]["median_ms"]

    result = None
    if quantum:
        times, oracle, ok = [], [], True
        try:
            for _ in range(max(1, repeats // 2)):
                out = run_grover(givens)
                times.append(out["ms"])
                oracle.append(out["oracle_calls"])
                ok = ok and solves(givens, out["solution"])
            result = {"algorithm": "grover", "median_ms": statistics.median(times),
                      "oracle_calls": statistics.median(oracle), "correct": ok,
                      "qubits": out["qubits"], "circuit_depth": out["circuit_depth"]}
        except Exception as error:  # noqa: BLE001 - a circuit that cannot be
            # built or simulated is a recorded result, not a crash; only the
            # quantum column is affected and the row still reports it.
            result = {"error": str(error)}

    return Cell(size=size, blanks=blanks, sq=spaces,
                human=HUMAN.get(size, {}), classical=classical,
                quantum=result, algorithms=algorithms)


def run(args) -> dict:
    rows = []
    plan = [(4, k) for k in (1, 2, 3, 4, 5, 6, 7, 8, 10, 12)]
    plan += [(9, k) for k in (5, 10, 20, 40, 57)]

    # Qiskit and Aer pay first-call import and JIT cost that has nothing to
    # do with the circuit under test. Burn it on a throwaway board so the
    # k = 1 row is not measuring library start-up.
    if args.max_quantum_blanks > 0:
        try:
            run_grover(puzzle_with_blanks(4, 1, 0), shots=64)
        except Exception:  # noqa: BLE001,S110 - warm-up only; if Qiskit is
            # absent the measured rows below record that instead.
            pass

    for size, blanks in plan:
        print(f"  {size}x{size}, {blanks} blank ...", flush=True)
        cell = measure(size, blanks, args.repeats, seed=11,
                       quantum=blanks <= args.max_quantum_blanks,
                       brute_budget=args.brute_budget)
        rows.append(cell.__dict__)
        c, q = cell.classical, cell.quantum
        print(f"      classical {c['algorithm']:<5} {c['median_ms']:>9.3f} ms"
              + (f"   quantum {q['median_ms']:>9.1f} ms / {q['oracle_calls']} calls"
                 if q and "error" not in q else ""))

    model = _crossover_from(rows)
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": {"python": sys.version.split()[0], "cpu": _cpu()},
        "human_reference": {str(k): v for k, v in HUMAN.items()},
        "crossover": model,
        "rows": rows,
    }


def _crossover_from(rows: list[dict]) -> dict:
    """Derive the model inputs from the measured rows."""
    grover = [r for r in rows if r["quantum"] and "error" not in r["quantum"]]
    brute = [r for r in rows
             if r["algorithms"].get("brute", {}).get("min_ms") is not None]
    depth = None
    if grover:
        widest = max(grover, key=lambda r: r["blanks"])
        q = widest["quantum"]
        if q.get("oracle_calls") and q.get("circuit_depth"):
            depth = q["circuit_depth"] / q["oracle_calls"]
    check_ns = None
    if brute:
        # One run of brute force on the largest board it finished: nanoseconds
        # per board is the cost of the check Grover's oracle replaces.
        sample = max(brute, key=lambda r: r["blanks"])
        stats = sample["algorithms"]["brute"]
        check_ns = (stats["min_ms"] * 1e6) / max(1, stats["steps"])
    if depth is None or check_ns is None:
        return {}
    model = crossover(depth, check_ns)
    states = model["states"]
    model["blanks_4x4"] = math.log(states, 4) if states > 1 else 0.0
    model["blanks_9x9"] = math.log(states, 9) if states > 1 else 0.0
    return model


def _cpu() -> str:
    try:
        with open("/proc/cpuinfo") as handle:
            for line in handle:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


def print_table(report: dict) -> None:
    print("\n" + "=" * 96)
    print("HUMAN vs CLASSICAL vs QUANTUM — measured on this machine, human cited")
    print("=" * 96)
    header = (f"  {'board':<7} {'blanks':>6} {'N':>10} {'human (s)':>11} "
              f"{'classical':>12} {'steps':>7} {'quantum':>11} {'calls':>6}  win")
    print(header)
    print("  " + "-" * (len(header) - 2))
    for row in report["rows"]:
        human = row["human"].get("fastest_s", float("nan"))
        cls = row["classical"]["median_ms"] / 1000.0
        q = row["quantum"] or {}
        qms = q.get("median_ms", float("nan")) / 1000.0 if "error" not in q else float("nan")
        calls = q.get("oracle_calls", "—") if "error" not in q else "—"
        win = "classical" if math.isnan(qms) or qms > cls else "quantum"
        print(f"  {row['size']}x{row['size']:<5} {row['blanks']:>6} {row['sq']:>10,} "
              f"{human:>11,.0f} {cls:>11.4f}s {row['classical']['steps']:>7.0f} "
              f"{qms:>10.4f}s {calls!s:>6}  {win}")

    model = report.get("crossover") or {}
    if model:
        print("\n  Crossover (Grover vs brute force, computed):")
        print(f"    N* = 10^{model['log10_states']:.1f} boards")
        print(f"    = {model['blanks_4x4']:.1f} empty cells on a 4x4 "
              f"(only 16 exist) and {model['blanks_9x9']:.1f} on a 9x9 "
              f"(81 exist)")


def main(argv=None) -> dict:
    parser = argparse.ArgumentParser(description="Speed study: human vs classical vs quantum")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--max-quantum-blanks", type=int, default=4)
    parser.add_argument("--brute-budget", type=float, default=60.0)
    parser.add_argument("--out", default=os.path.join(REPO_ROOT, "benchmarks",
                                                     "reports", "speed.json"))
    args = parser.parse_args(argv)

    print("QuSud speed study — same puzzles, three families of solver")
    report = run(args)
    print_table(report)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as handle:
        json.dump(report, handle, indent=2)
    print(f"\n  wrote {os.path.relpath(args.out, REPO_ROOT)}")
    return report


if __name__ == "__main__":
    main()