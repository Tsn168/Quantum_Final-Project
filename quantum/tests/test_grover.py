"""Tests for full-board Grover (Easy level): no classical solving anywhere.

Run from the repository root:  python -m pytest -q quantum/tests/test_grover.py
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

QUANTUM_DIR = Path(__file__).resolve().parent.parent
for path in (str(QUANTUM_DIR), str(QUANTUM_DIR.parent)):
    if path not in sys.path:
        sys.path.insert(0, path)

import numpy as np                                                # noqa: E402
from qiskit import QuantumCircuit, QuantumRegister                # noqa: E402
from qiskit.quantum_info import Statevector                       # noqa: E402

import grover                                                     # noqa: E402
import sudoku_utils                                               # noqa: E402
from backend.puzzle_generator.generator import EASY_MAX_BLANKS    # noqa: E402
from encoder import VALUE_TO_BITS, decode_bitstring               # noqa: E402

SOLUTION = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 1],
    [4, 1, 2, 3],
]


def blank_out(cells):
    board = [row[:] for row in SOLUTION]
    for r, c in cells:
        board[r][c] = 0
    return board


# EASY_MAX_BLANKS blanks that share rows, columns and boxes (blank-vs-blank
# pairs and blank-vs-given constants both matter).
K_BLANKS = [(0, 0), (0, 1), (1, 0), (2, 3), (3, 2), (1, 3)][:EASY_MAX_BLANKS]


class NoClassicalSolveTests(unittest.TestCase):
    def test_run_solves_k_blanks_without_the_classical_solver(self):
        board = blank_out(K_BLANKS)
        with mock.patch.object(sudoku_utils, "solve",
                               side_effect=AssertionError("classical solve called")), \
             mock.patch.object(sudoku_utils, "propagate",
                               side_effect=AssertionError("classical propagate called")), \
             mock.patch.object(grover, "save_circuit_png") as save_circuit:
            result = grover.run(board, seed=11)
        self.assertEqual(result["status"], "done")
        self.assertTrue(result["correct"])
        self.assertEqual(result["solution"], SOLUTION)
        self.assertEqual(result["searched_cells"], [list(cell) for cell in sorted(K_BLANKS)])
        save_circuit.assert_called_once_with(mock.ANY, board, "grover")
        self.assertEqual(result["oracle_calls"], grover.grover_iterations(len(K_BLANKS)))
        # measurement_counts keys are full 32-bit boards that keep every given.
        for bits in result["measurement_counts"]:
            self.assertEqual(len(bits), 32)
            self.assertTrue(sudoku_utils.consistent_with_givens(decode_bitstring(bits), board))

    def test_conflicting_givens_are_reported_not_solved(self):
        board = blank_out([(2, 3), (3, 2)])
        board[0][1] = 1                       # two 1s in row 0
        with mock.patch.object(grover, "save_circuit_png") as save_circuit:
            result = grover.run(board, seed=3)
        self.assertEqual(result["status"], "did_not_finish")
        self.assertFalse(result["correct"])
        self.assertIsNone(result["solution"])
        save_circuit.assert_not_called()


class CircuitShapeTests(unittest.TestCase):
    def test_data_register_has_two_qubits_per_blank(self):
        for k in range(1, len(K_BLANKS) + 1):
            board = blank_out(K_BLANKS[:k])
            qc, data = grover.build_grover_circuit(board, num_iterations=1)
            self.assertEqual(len(data), 2 * k)
            self.assertEqual(qc.qregs[0].name, "data")
            self.assertEqual(qc.qregs[0].size, 2 * k)
            self.assertEqual(qc.num_clbits, 2 * k)
            layout = grover.oracle_layout(board)
            self.assertEqual(qc.num_qubits, 2 * k + layout["num_ancillas"] + 1)


class OracleTests(unittest.TestCase):
    def check_oracle_marks_only(self, board, solution):
        layout = grover.oracle_layout(board)
        blanks = layout["blanks"]
        n_data, n_anc = 2 * len(blanks), layout["num_ancillas"]
        data = QuantumRegister(n_data, "data")
        anc = QuantumRegister(n_anc, "anc")
        phase = QuantumRegister(1, "phase")
        qc = QuantumCircuit(data, anc, phase)
        grover.build_oracle(qc, board, list(data), anc, phase[0])

        # Phase qubit in |->: the oracle must map |x>|0..0>|-> to
        # (-1 if x is the solution else +1) * the same state, which means the
        # data is untouched and every ancilla is back in |0>.
        marked = 0
        for i, (r, c) in enumerate(blanks):
            low, high = VALUE_TO_BITS[solution[r][c]]
            marked |= (low << (2 * i)) | (high << (2 * i + 1))

        minus = Statevector.from_label("-")
        for x in range(4 ** len(blanks)):
            before = minus.tensor(Statevector.from_int(x, 2 ** (n_data + n_anc)))
            after = before.evolve(qc)
            expected = -1.0 if x == marked else 1.0
            self.assertTrue(np.isclose(before.inner(after), expected),
                            f"state {x:0{n_data}b}: <before|after> = {before.inner(after)}")

    def test_oracle_marks_only_the_solution_one_blank(self):
        self.check_oracle_marks_only(blank_out([(3, 3)]), SOLUTION)

    def test_oracle_marks_only_the_solution_two_blanks(self):
        # (2,3) and (3,2) share a box: exercises the blank-vs-blank check.
        self.check_oracle_marks_only(blank_out([(2, 3), (3, 2)]), SOLUTION)

    def test_oracle_marks_only_the_solution_two_blanks_in_one_row(self):
        self.check_oracle_marks_only(blank_out([(0, 0), (0, 1)]), SOLUTION)


if __name__ == "__main__":
    unittest.main()
