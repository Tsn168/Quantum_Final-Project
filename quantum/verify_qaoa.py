# verify_qaoa.py
# Owner: Somnang
#
# Randomized verification for the Hard-level QAOA solver.
#
# Generates fresh 9×9 puzzles with Nike's generator and runs the full
# `qaoa.run()` path: QAOA commits a small constrained sub-problem, the
# classical solver completes the rest, and the completed board is checked
# for validity and against the generator's unique solution.
#
# Usage:  python verify_qaoa.py [trials]

import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.puzzle_generator import generate_puzzle

from qaoa import run


def main(n_trials=10, seed=0):
    random.seed(seed)
    print("=" * 66)
    print(f"Randomized QAOA verification — {n_trials} generated Hard puzzles")
    print("=" * 66)

    passed, feasible, ratios, evaluations = 0, [], [], []
    for trial in range(1, n_trials + 1):
        puzzle = generate_puzzle('hard')
        result = run(puzzle['givens'], seed=trial)

        solved = result['solution']
        matches = (solved is not None
                   and all(solved[i][j] == puzzle['solution'][i][j]
                           for i in range(9) for j in range(9)))
        ok = result['correct'] and matches
        passed += ok

        feasible.append(result['feasible_probability'] or 0.0)
        ratios.append(result['approximation_ratio'] or 0.0)
        evaluations.append(result['circuit_evaluations'])

        print(f"\nTrial {trial}: sub-cells={result['sub_cells']} "
              f"→ {result['sub_values']}  |  qubits={result['qubits']}")
        print(f"  status={result['status']}  correct={result['correct']}  "
              f"matches_unique={matches}  ratio={result['approximation_ratio']:.2f}  "
              f"evaluations={result['circuit_evaluations']}  "
              f"{'✅' if ok else '❌'}")

    print("\n" + "=" * 66)
    print(f"RESULT: {passed}/{n_trials} puzzles solved "
          f"{'✅ ALL PASSED' if passed == n_trials else '❌ FAILURES'}")
    print(f"avg feasible_prob={statistics.mean(feasible):.2f}  "
          f"avg approx_ratio={statistics.mean(ratios):.2f}  "
          f"avg evaluations={statistics.mean(evaluations):.0f}")
    print("=" * 66)
    return passed == n_trials


if __name__ == '__main__':
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    sys.exit(0 if main(trials) else 1)
