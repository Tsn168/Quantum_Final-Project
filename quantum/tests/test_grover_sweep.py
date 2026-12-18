"""Tests for the Grover size sweep that draws the qubit wall (Rayu).

Run from the repository root:

    python -m unittest quantum.tests.test_grover_sweep

The sweep's expensive half is sampling the circuits on Aer. The
tests here exercise the cheap, decision-carrying half: which cells are
blanked, how many oracle calls each search size needs, and whether the row
the figure reads is assembled with the fields it indexes. Sampling itself is
stubbed out with a fixed counts dict so the row assembly can be checked
without a multi-hour simulation.
"""

import math
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
for path in (str(REPO_ROOT), str(REPO_ROOT / "quantum")):
    if path not in sys.path:
        sys.path.insert(0, path)

try:
    from experiments import grover_sweep
except ImportError as error:             # qiskit / mitiq not installed
    grover_sweep = None
    IMPORT_ERROR = str(error)
else:
    IMPORT_ERROR = ""

BLANK_SEQUENCE = [(0, 1), (1, 2), (2, 0), (3, 3)]


@unittest.skipIf(grover_sweep is None, f"qiskit/mitiq not installed: {IMPORT_ERROR}")
class BlankPlacementTests(unittest.TestCase):
    def test_each_k_blanks_exactly_the_first_k_cells_of_the_sequence(self):
        # The first four cells are the ones the report's old table used; the
        # rest continue in reading order so the cap can be reached at k = 12.
        self.assertEqual(grover_sweep.BLANK_SEQUENCE[:4], BLANK_SEQUENCE)
        self.assertEqual(len(grover_sweep.BLANK_SEQUENCE), 16)
        self.assertEqual(len(set(grover_sweep.BLANK_SEQUENCE)), 16)
        for k in range(1, 17):
            board = grover_sweep.board_with_blanks(k)
            blanks = [(row, col) for row in range(4) for col in range(4)
                      if board[row][col] == 0]
            self.assertEqual(sorted(blanks),
                             sorted(grover_sweep.BLANK_SEQUENCE[:k]))

    def test_every_other_cell_keeps_the_reported_solution(self):
        for k in range(1, 17):
            board = grover_sweep.board_with_blanks(k)
            for row in range(4):
                for col in range(4):
                    if (row, col) in grover_sweep.BLANK_SEQUENCE[:k]:
                        continue
                    self.assertEqual(board[row][col],
                                     grover_sweep.GROVER_SOLUTION[row][col])

    def test_the_shared_solution_is_not_mutated(self):
        before = [row[:] for row in grover_sweep.GROVER_SOLUTION]
        for k in range(1, 17):
            board = grover_sweep.board_with_blanks(k)
            board[0][0] = 0                   # returned board must be a copy
        self.assertEqual(grover_sweep.GROVER_SOLUTION, before)


@unittest.skipIf(grover_sweep is None, f"qiskit/mitiq not installed: {IMPORT_ERROR}")
class OracleCallArithmeticTests(unittest.TestCase):
    """The sweep's oracle-call count must be the solver's √N iteration count."""

    EXPECTED = {1: 1, 2: 3, 3: 6, 4: 12}

    def test_the_formula_gives_the_reported_counts(self):
        for k, expected in self.EXPECTED.items():
            self.assertEqual(
                max(1, math.floor((math.pi / 4) * math.sqrt(4 ** k))), expected)

    def _run_k_offline(self, k):
        # Fixed counts stand in for Aer; the fields under test (oracle calls,
        # search space, circuit size) are computed before any sampling.
        counts = {"0" * 32: 16}
        with mock.patch.object(grover_sweep.noise, "counts_of",
                               lambda *args, **kwargs: dict(counts)):
            return grover_sweep.run_k(k, None, shots=16, seed=3)

    def test_run_k_reports_the_formula_count_and_search_space(self):
        for k, expected in self.EXPECTED.items():
            row = self._run_k_offline(k)
            self.assertEqual(row["oracle_calls"], expected)
            self.assertEqual(row["search_space"], 4 ** k)
            self.assertEqual(row["empty_cells"], k)
            self.assertEqual(row["blanks"], [list(cell) for cell in BLANK_SEQUENCE[:k]])

    def test_the_cap_is_crossed_at_k_12_and_only_there(self):
        cap = grover_sweep.AER_QUBIT_CAP
        self.assertEqual(cap, 63)
        # Built from the oracle layout rather than building 12 circuits: under
        # the empty-cell encoding a circuit is 2k data + ancilla + 1 phase.
        from grover import oracle_layout
        for k in range(1, 17):
            board = grover_sweep.board_with_blanks(k)
            qubits = 2 * k + oracle_layout(board)["num_ancillas"] + 1
            self.assertEqual(qubits > cap, k >= 12,
                             f"k={k}: {qubits} qubits vs cap {cap}")
        # The early-return branch: a 69-qubit circuit must come back with no
        # simulation fields and without touching a device. The build is stubbed
        # because the real k = 12 circuit takes about a minute to construct.
        fake = mock.Mock(num_qubits=69, depth=lambda: 517779)
        with mock.patch.object(grover_sweep, "build_grover_circuit",
                               return_value=(fake, [])):
            over = grover_sweep.run_k(12, None, shots=16)
        self.assertTrue(over["above_cap"])
        self.assertGreater(over["qubits"], cap)
        self.assertIsNone(over["ideal"])
        self.assertIsNone(over["noisy"])

    def test_a_circuit_below_the_cap_but_too_deep_is_built_not_simulated(self):
        row = grover_sweep.run_k(grover_sweep.IDEAL_MAX_K + 1, None, shots=16)
        self.assertFalse(row["above_cap"])
        self.assertIsNone(row["ideal"])
        self.assertEqual(row["qubits"], 18)           # k = 5 under this encoding

    def test_the_measured_board_decodes_against_its_own_blanks(self):
        # The sweep blanks different cells from the fixed Easy puzzle, so the
        # quality has to be read against the sweep's board. For k = 1 the only
        # blank is (0,1), whose solution digit is 2 -> Qiskit bits "10".
        counts = {"10": 16}
        with mock.patch.object(grover_sweep.noise, "counts_of",
                               lambda *args, **kwargs: dict(counts)):
            row = grover_sweep.run_k(1, None, shots=16, seed=3)
        self.assertEqual(row["ideal"]["p_correct"], 1.0)


@unittest.skipIf(grover_sweep is None, f"qiskit/mitiq not installed: {IMPORT_ERROR}")
class RowShapeTests(unittest.TestCase):
    """What benchmarks/figures.py reads off each row must be present."""

    def _row(self, k):
        counts = {"0" * 32: 16}
        with mock.patch.object(grover_sweep.noise, "counts_of",
                               lambda *args, **kwargs: dict(counts)):
            return grover_sweep.run_k(k, None, shots=16, seed=3)

    def test_a_simulated_row_carries_the_figure_fields(self):
        row = self._row(1)
        for field in ("empty_cells", "qubits", "circuit_depth", "above_cap",
                      "ideal", "noisy", "mitigated", "recovery", "depth_by_scale"):
            self.assertIn(field, row)
        self.assertIsInstance(row["ideal"]["p_correct"], float)
        self.assertIsInstance(row["noisy"]["p_correct"], float)
        self.assertIsInstance(row["mitigated"], float)
        self.assertEqual(len(row["depth_by_scale"]),
                         len(grover_sweep.SCALE_FACTORS))

    def test_a_row_above_the_noisy_budget_reports_ideal_but_no_noise_result(self):
        row = self._row(grover_sweep.NOISY_MAX_K + 1)
        self.assertIsNone(row["noisy"])
        self.assertIsNone(row["mitigated"])
        self.assertIsNone(row["recovery"])
        self.assertIsNotNone(row["ideal"])

    def test_no_measured_noise_gap_does_not_divide_by_zero(self):
        # Every shot decodes to the right board, so ideal and noisy are both
        # 1.0: there is no gap to recover and recovery must be None, not a
        # ZeroDivisionError.
        ideal_counts = {"10": 16}          # k = 1, blank (0,1), digit 2
        with mock.patch.object(grover_sweep.noise, "counts_of",
                               lambda *args, **kwargs: dict(ideal_counts)):
            row = grover_sweep.run_k(1, None, shots=16, seed=3)
        self.assertEqual(row["ideal"]["p_correct"], 1.0)
        self.assertEqual(row["noisy"]["p_correct"], 1.0)
        self.assertIsNone(row["recovery"])


if __name__ == "__main__":
    unittest.main()
