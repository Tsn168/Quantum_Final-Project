"""Tests for unique-puzzle circuit PNG storage."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qiskit import QuantumCircuit

QUANTUM_DIR = Path(__file__).resolve().parent.parent
if str(QUANTUM_DIR) not in sys.path:
    sys.path.insert(0, str(QUANTUM_DIR))

import circuit_artifacts  # noqa: E402


class CircuitArtifactTests(unittest.TestCase):
    def test_saves_one_png_per_puzzle_and_step(self):
        board = [[1, 0], [0, 1]]
        circuit = QuantumCircuit(1)
        circuit.h(0)

        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(circuit_artifacts, "FIGURES_DIR", Path(directory)), \
                mock.patch.object(circuit, "draw", wraps=circuit.draw) as draw:
            first = circuit_artifacts.save_circuit_png(circuit, board, "qaoa", step=1)
            duplicate = circuit_artifacts.save_circuit_png(circuit, board, "qaoa", step=1)
            next_step = circuit_artifacts.save_circuit_png(circuit, board, "qaoa", step=2)
            other_puzzle = circuit_artifacts.save_circuit_png(
                circuit, [[1, 0], [1, 1]], "qaoa", step=1)
            grover = circuit_artifacts.save_circuit_png(circuit, board, "grover")
            self.assertTrue(first.is_file())
            self.assertTrue(next_step.is_file())
            self.assertTrue(other_puzzle.is_file())
            self.assertTrue(grover.is_file())
            self.assertEqual(first.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

        self.assertEqual(first.suffix, ".png")
        self.assertEqual(first.parent.name, "qaoa_circuite")
        self.assertEqual(grover.parent.name, "grover_circuite")
        self.assertEqual(first, duplicate)
        self.assertNotEqual(first, next_step)
        self.assertNotEqual(first, other_puzzle)
        self.assertEqual(draw.call_count, 4)


if __name__ == "__main__":
    unittest.main()
