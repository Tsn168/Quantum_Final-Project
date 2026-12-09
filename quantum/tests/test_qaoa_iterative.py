"""Tests for the iterative QAOA solver (Hard level): no classical completion.

Run from the repository root:  python -m pytest -q quantum/tests/test_qaoa_iterative.py
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

QUANTUM_DIR = Path(__file__).resolve().parent.parent
for path in (str(QUANTUM_DIR), str(QUANTUM_DIR.parent)):
    if path not in sys.path:
        sys.path.insert(0, path)

import qaoa                                                       # noqa: E402


# Produced by backend/puzzle_generator generate_puzzle("hard") (25 givens,
# unique solution); fixed here so the run is deterministic under a seed.
GIVENS = [
    [1, 0, 0, 8, 7, 0, 9, 0, 0],
    [3, 6, 0, 0, 2, 0, 0, 0, 5],
    [8, 0, 7, 0, 0, 0, 0, 0, 4],
    [6, 0, 0, 0, 0, 2, 0, 0, 0],
    [0, 0, 8, 0, 0, 0, 0, 0, 0],
    [5, 7, 3, 0, 0, 0, 8, 4, 0],
    [0, 0, 6, 9, 0, 1, 0, 0, 0],
    [2, 0, 0, 0, 0, 0, 0, 9, 0],
    [0, 0, 4, 0, 0, 0, 6, 0, 3],
]

SOLUTION = [
    [1, 4, 2, 8, 7, 5, 9, 3, 6],
    [3, 6, 9, 1, 2, 4, 7, 8, 5],
    [8, 5, 7, 3, 9, 6, 2, 1, 4],
    [6, 9, 1, 4, 8, 2, 3, 5, 7],
    [4, 2, 8, 5, 3, 7, 1, 6, 9],
    [5, 7, 3, 6, 1, 9, 8, 4, 2],
    [7, 3, 6, 9, 4, 1, 5, 2, 8],
    [2, 8, 5, 7, 6, 3, 4, 9, 1],
    [9, 1, 4, 2, 5, 8, 6, 7, 3],
]

RACE = dict(p=qaoa.RACE_P, maxiter=qaoa.RACE_MAXITER, restarts=qaoa.RACE_RESTARTS)


def blanks(board):
    return {(r, c) for r in range(9) for c in range(9) if board[r][c] == 0}


def forbidden(*_args, **_kwargs):
    raise AssertionError("classical solver called from the QAOA player")


class IterativeQaoaSolvesWithoutClassicalHelp(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with mock.patch.object(qaoa.sudoku_utils, "solve", side_effect=forbidden), \
                mock.patch.object(qaoa.sudoku_utils, "propagate", side_effect=forbidden), \
                mock.patch.object(qaoa, "save_circuit_png") as save_circuit:
            cls.result = qaoa.run(GIVENS, seed=3, **RACE)
            cls.saved_circuits = save_circuit.call_args_list

    def test_fills_the_whole_board_correctly(self):
        self.assertEqual(self.result["status"], "done", self.result["reason"])
        self.assertTrue(self.result["correct"])
        self.assertEqual(self.result["solution"], SOLUTION)

    def test_every_blank_was_committed_by_qaoa(self):
        cells = [tuple(cell) for cell in self.result["sub_cells"]]
        self.assertEqual(set(cells), blanks(GIVENS))
        self.assertEqual(len(cells), len(blanks(GIVENS)))       # each exactly once
        for (r, c), value in zip(cells, self.result["sub_values"]):
            self.assertEqual(value, SOLUTION[r][c])

    def test_reports_steps_attempts_and_aggregates(self):
        result = self.result
        self.assertGreaterEqual(result["steps"], 2)
        self.assertGreaterEqual(result["attempts"], 1)
        self.assertLessEqual(result["qubits"], qaoa.STEP_QUBIT_BUDGET)
        self.assertEqual(result["search_cost"]["value"], result["circuit_evaluations"])
        self.assertGreaterEqual(result["circuit_evaluations"], len(result["cost_history"]))
        self.assertTrue(0.0 <= result["approximation_ratio"] <= 1.0)
        self.assertEqual(len(self.saved_circuits), result["steps"])
        self.assertTrue(all(call.args[1:3] == (GIVENS, "qaoa")
                            for call in self.saved_circuits))
        self.assertEqual([call.kwargs["step"] for call in self.saved_circuits],
                         list(range(1, result["steps"] + 1)))


class DeadEndIsReportedNotFaked(unittest.TestCase):

    def test_unsolvable_board_ends_as_did_not_finish(self):
        # (0, 1) is 4 in the unique solution; 2 is a legal candidate there, so
        # the board starts consistent but no completion exists.
        board = [row[:] for row in GIVENS]
        self.assertIn(2, qaoa.sudoku_utils.candidates(board, 0, 1))
        board[0][1] = 2
        with mock.patch.object(qaoa, "save_circuit_png") as save_circuit:
            result = qaoa.run(board, seed=0, max_attempts=2, **RACE)
        self.assertEqual(result["status"], "did_not_finish")
        self.assertEqual(result["reason"], "dead end")
        self.assertEqual(result["attempts"], 2)
        self.assertIsNone(result["solution"])
        self.assertFalse(result["correct"])
        save_circuit.assert_not_called()

    def test_wrong_commit_restarts_from_the_givens(self):
        # Sabotage the first commit of every attempt with a wrong digit: the
        # player must hit a dead end, restart, and give up after the cap.
        real = qaoa.choose_commit
        calls = {"n": 0}

        def sabotaged(feasible, commit=qaoa.DEFAULT_COMMIT, guess=True):
            chosen = real(feasible, commit, guess)
            if sabotaged.first_of_attempt and chosen:
                sabotaged.first_of_attempt = False
                return {position: 9 if value != 9 else 1 for position, value in chosen.items()}
            return chosen

        real_select = qaoa.select_step_cells

        def select(board, *args, **kwargs):
            if board == GIVENS:
                sabotaged.first_of_attempt = True
                calls["n"] += 1
            return real_select(board, *args, **kwargs)

        sabotaged.first_of_attempt = True
        with mock.patch.object(qaoa, "choose_commit", sabotaged), \
                mock.patch.object(qaoa, "select_step_cells", select):
            result = qaoa.run(GIVENS, seed=0, max_attempts=3, **RACE)
        self.assertEqual(result["status"], "did_not_finish")
        self.assertIsNone(result["solution"])
        self.assertEqual(result["attempts"], 3)
        self.assertGreaterEqual(calls["n"], 3)                  # restarted from the givens


class CommitRule(unittest.TestCase):

    FEASIBLE = [(50, [3, 5, 7]), (30, [3, 6, 7]), (5, [3, 5, 8])]

    def test_sample_commits_the_most_frequent_feasible_sample(self):
        self.assertEqual(qaoa.choose_commit(self.FEASIBLE, "sample"), {0: 3, 1: 5, 2: 7})

    def test_consensus_commits_only_unanimous_cells(self):
        self.assertEqual(qaoa.choose_commit(self.FEASIBLE, "consensus"), {0: 3})

    def test_consensus_without_agreement_guesses_the_strongest_marginal(self):
        feasible = [(50, [5, 7]), (30, [6, 7 + 1]), (5, [6, 7])]
        # cell 1 is 7 in 55/85 shots, cell 0 is 5 in 50/85
        self.assertEqual(qaoa.choose_commit(feasible, "consensus", guess=True), {1: 7})
        self.assertEqual(qaoa.choose_commit(feasible, "consensus", guess=False), {})

    def test_no_feasible_sample_commits_nothing(self):
        self.assertEqual(qaoa.choose_commit([], "sample"), {})


if __name__ == "__main__":
    unittest.main()
