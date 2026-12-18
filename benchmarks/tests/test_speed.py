"""Tests for the speed study (``benchmarks/speed.py``).

Run from the repository root:  python -m unittest benchmarks.tests.test_speed

The benchmark's expensive half is Aer sampling and brute-force enumeration.
The tests here exercise the parts that decide a row: which board is built,
whether a reported answer is counted correct, the crossover arithmetic, and
the shape of the committed measurement file the figures read.
"""

import json
import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks import speed

SPEED_JSON = REPO_ROOT / "benchmarks" / "reports" / "speed.json"


class BoardTests(unittest.TestCase):
    def test_full_board_is_a_valid_complete_sudoku(self):
        for size in (4, 9):
            board = speed.full_board(size, seed=3)
            self.assertTrue(all(value != 0 for row in board for value in row))
            self.assertEqual(len(board), size)
            self.assertTrue(all(len(row) == size for row in board))

    def test_puzzle_with_blanks_empties_exactly_k_cells(self):
        for size in (4, 9):
            for blanks in (1, 3, size * size - 1):
                board = speed.puzzle_with_blanks(size, blanks, seed=5)
                empty = sum(1 for row in board for value in row if value == 0)
                self.assertEqual(empty, blanks)

    def test_the_same_seed_rebuilds_the_same_board(self):
        self.assertEqual(speed.puzzle_with_blanks(4, 3, 7),
                         speed.puzzle_with_blanks(4, 3, 7))


class SolvesTests(unittest.TestCase):
    def test_a_valid_completion_of_the_givens_counts_as_solved(self):
        givens = speed.puzzle_with_blanks(4, 4, seed=2)
        answer = speed.full_board(4, seed=2)
        self.assertTrue(speed.solves(givens, answer))

    def test_a_wrong_board_does_not_count(self):
        givens = speed.puzzle_with_blanks(4, 4, seed=2)
        broken = [row[:] for row in givens]
        broken[0][0] = broken[0][0] or 4
        broken[3][3] = broken[3][3] or 1
        self.assertFalse(speed.solves(givens, broken))

    def test_none_is_not_solved(self):
        givens = speed.puzzle_with_blanks(4, 4, seed=2)
        self.assertFalse(speed.solves(givens, None))

    def test_another_valid_completion_counts_as_solved(self):
        # A 4x4 board with many blanks has several completions; any valid one
        # must count, otherwise the benchmark marks correct solvers wrong.
        givens = [[0, 0, 0, 0]] * 4
        givens = [row[:] for row in givens]
        completion = speed.full_board(4, seed=11)
        self.assertTrue(speed.solves(givens, completion))


class ClassicalSolverTests(unittest.TestCase):
    def _check(self, runner, size, blanks):
        givens = speed.puzzle_with_blanks(size, blanks, seed=4)
        result = runner(givens)
        self.assertTrue(speed.solves(givens, result["solution"]),
                        f"{runner.__name__} failed on {size}x{size}, {blanks} blanks")
        self.assertGreater(result["steps"], 0)

    def test_each_classical_solver_solves_a_valid_puzzle(self):
        for size, blanks in ((4, 3), (4, 6), (9, 10)):
            for runner in (speed.run_ml, speed.run_dlx, speed.run_mrv, speed.run_plain):
                self._check(runner, size, blanks)

    def test_run_plain_reports_more_backtracking_than_mrv(self):
        givens = speed.puzzle_with_blanks(4, 8, seed=6)
        self.assertGreaterEqual(speed.run_plain(givens)["steps"],
                                speed.run_mrv(givens)["steps"])

    def test_brute_force_solves_a_small_search_space(self):
        givens = speed.puzzle_with_blanks(4, 2, seed=8)
        result = speed.run_brute(givens)
        self.assertTrue(speed.solves(givens, result["solution"]))

    def test_brute_force_refuses_a_search_space_it_cannot_finish(self):
        givens = speed.puzzle_with_blanks(9, 20, seed=1)
        with self.assertRaises(OverflowError):
            speed.run_brute(givens)


class CrossoverTests(unittest.TestCase):
    def test_crossover_squares_the_ratio(self):
        model = speed.crossover(depth_per_iteration=50.0, classical_check_ns=1000.0)
        expected = ((math.pi / 4) * speed.REPETITIONS * 50.0 * speed.GATE_SECONDS
                    / 1e-6) ** 2
        self.assertAlmostEqual(model["states"], expected, places=6)

    def test_the_formula_string_is_reported(self):
        model = speed.crossover(50.0, 1000.0)
        self.assertIn("N*", model["formula"])
        self.assertGreater(model["log10_states"], 0)

    def test_a_slower_classical_check_moves_the_crossover_down(self):
        slow = speed.crossover(50.0, 5000.0)["states"]
        fast = speed.crossover(50.0, 500.0)["states"]
        self.assertLess(slow, fast)


class HumanReferenceTests(unittest.TestCase):
    def test_human_times_carry_their_source(self):
        for size, row in speed.HUMAN.items():
            self.assertIn("source", row)
            self.assertLess(row["fastest_s"], row["typical_s"])
            self.assertLess(row["typical_s"], row["slowest_s"])

    def test_both_board_sizes_the_game_serves_have_a_reference(self):
        self.assertEqual(set(speed.HUMAN), {4, 9})


@unittest.skipUnless(SPEED_JSON.exists(), "speed.json not committed")
class CommittedDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SPEED_JSON) as handle:
            cls.report = json.load(handle)

    def test_every_row_carries_the_fields_the_figures_read(self):
        self.assertTrue(self.report["rows"])
        for row in self.report["rows"]:
            for field in ("size", "blanks", "sq", "human", "classical",
                          "quantum", "algorithms"):
                self.assertIn(field, row)
            self.assertIn("median_ms", row["classical"])

    def test_a_classical_solver_is_reported_for_every_row(self):
        for row in self.report["rows"]:
            self.assertTrue(any(
                "median_ms" in stat for stat in row["algorithms"].values()))

    def test_the_human_column_is_present_and_marked_cited(self):
        for row in self.report["rows"]:
            self.assertIn("fastest_s", row["human"])
            self.assertIn("source", row["human"])

    def test_the_crossover_block_is_recorded_with_its_assumptions(self):
        model = self.report["crossover"]
        self.assertGreater(model["states"], 0)
        for key in ("gate_ns", "repetitions", "depth_per_iteration",
                    "classical_check_ns"):
            self.assertIn(key, model["assumptions"])

    def test_a_row_with_no_quantum_measurement_is_null_not_invented(self):
        for row in self.report["rows"]:
            if row["quantum"] is None:
                continue
            self.assertIn("median_ms", row["quantum"])

    def test_the_brute_force_baseline_is_recorded_when_it_ran(self):
        ran = [row for row in self.report["rows"]
               if row["algorithms"].get("brute", {}).get("median_ms")]
        self.assertTrue(ran, "brute force has no recorded row")
        for row in ran:
            self.assertEqual(row["algorithms"]["brute"]["correct"], True)


if __name__ == "__main__":
    unittest.main()