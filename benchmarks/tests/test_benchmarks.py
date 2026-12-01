"""Tests for Rayu's benchmark harness and cost models.

Run from the repository root:  python -m unittest benchmarks.tests.test_benchmarks
"""

import unittest

from benchmarks import cost
from benchmarks import harness


class GroverCostTests(unittest.TestCase):
    def test_iterations_match_the_solver_formula(self):
        # grover.py uses max(1, floor((π/4)·√N)); the cost model must agree.
        for blanks in range(1, 9):
            states = 4 ** blanks
            expected = max(1, int((3.141592653589793 / 4) * states ** 0.5))
            self.assertEqual(cost.grover_iterations(blanks), expected)

    def test_quantum_cost_is_below_brute_force(self):
        for blanks in range(1, 9):
            row = cost.grover_cost(blanks)
            self.assertLess(row.quantum_searches, row.brute_force_searches)
            self.assertGreater(row.speedup, 1.0)

    def test_speedup_grows_with_the_search_space(self):
        speedups = [cost.grover_cost(blanks).speedup for blanks in range(1, 9)]
        for smaller, larger in zip(speedups, speedups[1:]):
            self.assertLess(smaller, larger)

    def test_payload_flags_a_measured_cost_that_matches_theory(self):
        row = cost.grover_cost(3)
        payload = cost.grover_payload(
            {"search_cost": {"metric": "oracle_calls", "value": row.quantum_searches}}, 3)
        self.assertTrue(payload["measured_matches_theory"])
        self.assertEqual(payload["brute_force_searches"], 64)
        self.assertEqual(payload["quantum_searches"], row.quantum_searches)

    def test_payload_flags_a_measured_cost_that_does_not_match(self):
        payload = cost.grover_payload({"search_cost": {"value": 999}}, 3)
        self.assertFalse(payload["measured_matches_theory"])

    def test_payload_does_not_crash_on_a_missing_result(self):
        payload = cost.grover_payload({}, 0)
        self.assertIsNone(payload["measured_searches"])
        self.assertFalse(payload["measured_matches_theory"])

    def test_payload_without_a_search_does_not_claim_a_speedup(self):
        payload = cost.grover_payload({}, 0)
        self.assertNotIn("1.0×", payload["headline"])
        self.assertEqual(payload["headline"], "Grover has not searched this board yet.")

    def test_a_single_oracle_call_reads_naturally(self):
        payload = cost.grover_payload({}, 1)
        self.assertIn("1 oracle call for 4", payload["headline"])


class ApproximationRatioTests(unittest.TestCase):
    def test_a_distribution_on_the_optimum_scores_one(self):
        table = [0.0, 10.0, 20.0]
        self.assertAlmostEqual(cost.approximation_ratio(table, [1.0, 0.0, 0.0]), 1.0)

    def test_a_distribution_on_the_worst_state_scores_zero(self):
        table = [0.0, 10.0, 20.0]
        self.assertAlmostEqual(cost.approximation_ratio(table, [0.0, 0.0, 1.0]), 0.0)

    def test_a_uniform_distribution_lands_in_between(self):
        table = [0.0, 10.0, 20.0]
        ratio = cost.approximation_ratio(table, [1 / 3, 1 / 3, 1 / 3])
        self.assertTrue(0.0 < ratio < 1.0)

    def test_an_already_averaged_cost_gives_the_same_answer(self):
        table = [0.0, 10.0, 20.0]
        self.assertAlmostEqual(
            cost.approximation_ratio(table, observed_cost=10.0), 0.5)

    def test_a_flat_cost_table_is_trivially_optimal(self):
        self.assertEqual(cost.approximation_ratio([5.0, 5.0]), 1.0)

    def test_result_is_clamped_to_zero_and_one(self):
        self.assertEqual(cost.approximation_ratio([0.0, 10.0], observed_cost=-5.0), 1.0)
        self.assertEqual(cost.approximation_ratio([0.0, 10.0], observed_cost=50.0), 0.0)


class QaoaPayloadTests(unittest.TestCase):
    def test_payload_reports_both_solvers_side_by_side(self):
        quantum = {
            "correct": True,
            "search_cost": {"metric": "circuit_evaluations", "value": 150},
            "quantum": {"mode": "ideal", "approximation_ratio": 0.87},
            "approximation_ratio": 0.87,
            "feasible_probability": 0.22,
            "sub_cells": [[0, 0]],
            "sub_values": [3],
        }
        classical = {"correct": True, "search_cost": {"metric": "checks", "value": 41}}
        payload = cost.qaoa_payload(quantum, classical, optimal_cost=0.0)
        self.assertEqual(payload["approximation_ratio"], 0.87)
        self.assertEqual(payload["classical_checks"], 41)
        self.assertEqual(payload["circuit_evaluations"], 150)
        self.assertTrue(payload["quantum_found_the_answer"])
        self.assertIn("41 rule checks", payload["headline"])

    def test_payload_survives_an_unfinished_quantum_run(self):
        payload = cost.qaoa_payload(
            {"correct": False, "search_cost": {"value": 30}, "quantum": None},
            {"correct": True, "search_cost": {"value": 12}})
        self.assertIsNone(payload["approximation_ratio"])
        self.assertFalse(payload["quantum_found_the_answer"])
        self.assertNotIn("headline", payload)


class ResultsScreenTests(unittest.TestCase):
    def test_easy_payload_counts_the_searched_cells(self):
        results = {
            "level": "easy",
            "classical": {"correct": True, "search_cost": {"metric": "checks", "value": 7}},
            "quantum": {
                "correct": True,
                "search_cost": {"metric": "oracle_calls", "value": 6},
                "quantum": {"searched_cells": [[0, 0], [1, 2], [3, 3]]},
            },
        }
        payload = cost.results_screen_payload("easy", results)
        self.assertEqual(payload["level"], "easy")
        self.assertEqual(payload["grover"]["empty_cells"], 3)
        self.assertEqual(payload["grover"]["search_space"], 64)
        self.assertTrue(payload["grover"]["measured_matches_theory"])

    def test_hard_payload_uses_the_qaoa_block(self):
        results = {
            "level": "hard",
            "classical": {"correct": True, "search_cost": {"metric": "checks", "value": 30}},
            "quantum": {
                "correct": True,
                "search_cost": {"metric": "circuit_evaluations", "value": 120},
                "approximation_ratio": 0.75,
                "optimal_cost": 0.0,
                "quantum": {"mode": "ideal"},
            },
        }
        payload = cost.results_screen_payload("hard", results)
        self.assertIn("qaoa", payload)
        self.assertEqual(payload["qaoa"]["approximation_ratio"], 0.75)


class HarnessTests(unittest.TestCase):
    def test_simulated_human_is_labelled_simulated(self):
        human = harness.simulate_human([[0, 1], [0, 0]], ms_per_cell=100)
        self.assertTrue(human["simulated"])
        self.assertEqual(human["time_ms"], 300.0)

    def test_easy_run_records_three_players_and_a_grover_block(self):
        puzzle = {
            "givens": [[0, 2], [2, 0]],   # not a real 4x4, but the harness only
            "solution": [[1, 2], [2, 1]],  # checks shapes through the cost model
        }
        # Run the comparison only; the players need real modules and a real board.
        record = {"level": "easy",
                  "players": {"human": harness.simulate_human(puzzle["givens"]),
                              "classical": {"correct": True, "time_ms": 1.0,
                                            "search_cost": {"value": 2}},
                              "quantum": {"correct": True, "time_ms": 5.0,
                                          "search_cost": {"metric": "oracle_calls", "value": 3},
                                          "searched_cells": [[0, 0], [1, 1]]}}}
        comparison = harness.compare("easy", record, puzzle["solution"])
        self.assertEqual(comparison["correct"], {"classical": True, "quantum": True})
        self.assertEqual(comparison["search_cost"], {"classical": 2, "quantum": 3})
        self.assertEqual(comparison["grover"]["empty_cells"], 2)

    def test_summarize_averages_per_player(self):
        runs = [
            {"players": {"classical": {"correct": True, "time_ms": 2.0,
                                       "search_cost": {"value": 4}},
                         "quantum": {"correct": False, "time_ms": 6.0,
                                     "search_cost": {"value": 8}}}},
            {"players": {"classical": {"correct": True, "time_ms": 4.0,
                                       "search_cost": {"value": 6}},
                         "quantum": {"correct": True, "time_ms": 10.0,
                                     "search_cost": {"value": 12}}}},
        ]
        summary = harness.summarize(runs)
        self.assertEqual(summary["classical"]["correct_rate"], 1.0)
        self.assertEqual(summary["quantum"]["correct_rate"], 0.5)
        self.assertEqual(summary["classical"]["time_ms_mean"], 3.0)
        self.assertEqual(summary["quantum"]["search_cost_mean"], 10.0)


if __name__ == "__main__":
    unittest.main()
