"""Tests for the QAOA cost Hamiltonian (Rayu) and its exactness claims.

Run from the repository root:  python -m unittest quantum.tests.test_hamiltonian
"""

import itertools
import random
import sys
import unittest
from pathlib import Path

QUANTUM_DIR = Path(__file__).resolve().parent.parent
for path in (str(QUANTUM_DIR), str(QUANTUM_DIR.parent)):
    if path not in sys.path:
        sys.path.insert(0, path)

import numpy as np                                                # noqa: E402

from qaoa_hamiltonian import (CONFLICT, ONEHOT_PENALTY,          # noqa: E402
                              build_hamiltonian, describe)


SUB_9X9 = [
    ((1, 8), [3, 7, 8]),
    ((2, 8), [1, 3, 7, 8]),
    ((5, 8), [3, 8]),
]

SUB_4X4 = [
    ((0, 0), [1, 2]),
    ((0, 1), [1, 2, 3]),
]


def naive_cost(hamiltonian, index):
    """C(z) term by term, independent of the vectorized table."""
    total = 0.0
    for term in hamiltonian.terms:
        if term.kind == "onehot":
            block = hamiltonian.blocks[term.cells[0]]
            if sum((index >> q) & 1 for q in block.qubits) != 1:
                total += term.weight
        else:
            (i, bit_i), (j, bit_j) = term.qubits
            qi = hamiltonian.blocks[i].start + bit_i
            qj = hamiltonian.blocks[j].start + bit_j
            if ((index >> qi) & 1) and ((index >> qj) & 1):
                total += term.weight
    return total


class StructureTests(unittest.TestCase):
    def test_each_sub_cell_owns_one_contiguous_qubit_block(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        self.assertEqual(hamiltonian.n_qubits, 3 + 4 + 2)
        offset = 0
        for block in hamiltonian.blocks:
            self.assertEqual(block.start, offset)
            self.assertEqual(block.size, len(block.digits))
            offset += block.size

    def test_one_onehot_term_per_cell(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        onehot = [term for term in hamiltonian.terms if term.kind == "onehot"]
        self.assertEqual(len(onehot), len(SUB_9X9))
        self.assertTrue(all(term.weight == ONEHOT_PENALTY for term in onehot))

    def test_conflict_terms_cover_every_shared_candidate_of_a_shared_group(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        conflicts = [term for term in hamiltonian.terms if term.kind == "conflict"]
        expected = 0
        for left, right in itertools.combinations(hamiltonian.blocks, 2):
            # every cell in SUB_9X9 is in column 8, so all pairs share a group
            self.assertEqual(left.cell[1], right.cell[1])
            expected += len(set(left.digits) & set(right.digits))
        self.assertEqual(len(conflicts), expected)
        self.assertTrue(all(term.weight == CONFLICT for term in conflicts))

    def test_cells_that_do_not_share_a_group_get_no_conflict_term(self):
        hamiltonian = build_hamiltonian([((0, 0), [1, 2]), ((2, 2), [1, 2])], 4)
        conflicts = [term for term in hamiltonian.terms if term.kind == "conflict"]
        self.assertEqual(conflicts, [])

    def test_a_sub_cell_with_no_candidates_is_rejected(self):
        with self.assertRaises(ValueError):
            build_hamiltonian([((0, 0), [])], 4)

    def test_an_empty_sub_problem_is_rejected(self):
        with self.assertRaises(ValueError):
            build_hamiltonian([], 4)


class CostTableTests(unittest.TestCase):
    def test_vectorized_table_equals_the_term_by_term_sum(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        table = hamiltonian.cost_table()
        expected = np.array([naive_cost(hamiltonian, i) for i in range(1 << hamiltonian.n_qubits)])
        self.assertTrue(np.array_equal(table, expected))

    def test_minimum_cost_is_zero(self):
        self.assertEqual(build_hamiltonian(SUB_9X9, 9).cost_table().min(), 0.0)

    def test_only_feasible_states_reach_the_minimum(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        table = hamiltonian.cost_table()
        at_min = set(np.where(table <= 1e-9)[0].tolist())
        self.assertEqual(at_min, set(hamiltonian.canonical_states()))

    def test_every_invalid_state_costs_more_than_every_valid_one(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        table = hamiltonian.cost_table()
        canonical = set(hamiltonian.canonical_states())
        invalid = [index for index in range(1 << hamiltonian.n_qubits)
                   if index not in canonical]
        self.assertEqual(table[list(canonical)].max(), 0.0)
        self.assertGreaterEqual(table[invalid].min(), ONEHOT_PENALTY)

    def test_a_legal_but_conflicting_assignment_costs_a_conflict(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        index = hamiltonian.encode([3, 3, 8])     # two 3s in column 8
        digits = hamiltonian.decode(index)
        self.assertFalse(hamiltonian.is_feasible(digits))
        self.assertGreater(hamiltonian.cost_table()[index], 0.0)

    def test_a_cell_with_two_bits_set_is_not_canonical(self):
        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        block = hamiltonian.blocks[0]
        index = (1 << block.qubits[0]) | (1 << block.qubits[1])   # two digits in cell 0
        self.assertFalse(hamiltonian.is_canonical(index))
        self.assertGreater(hamiltonian.cost_table()[index], 0.0)


class BoardScoringTests(unittest.TestCase):
    def test_energy_agrees_with_the_bitstring_table(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        table = hamiltonian.cost_table()
        for digits in itertools.product(*[block.digits for block in hamiltonian.blocks]):
            index = hamiltonian.encode(list(digits))
            self.assertAlmostEqual(hamiltonian.energy(list(digits)), table[index])

    def test_a_valid_board_scores_lower_than_an_invalid_one(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        valid = hamiltonian.decode(hamiltonian.encode([3, 1, 8]))
        self.assertEqual(hamiltonian.violations(valid), [])
        invalid = [3, 3, 3]           # repeated digit in a shared column
        self.assertTrue(hamiltonian.violations(invalid))
        self.assertLess(hamiltonian.energy(valid), hamiltonian.energy(invalid))

    def test_a_non_candidate_digit_is_a_violation(self):
        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        self.assertTrue(hamiltonian.violations([4, 1]))   # 4 is not a candidate
        self.assertEqual(hamiltonian.violations([1, 2]), [])

    def test_violations_name_the_cells_involved(self):
        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        problems = hamiltonian.violations([2, 2])
        self.assertTrue(any("both use 2" in problem for problem in problems))

    def test_encode_decode_round_trip(self):
        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        for digits in ([3, 1, 8], [7, 1, 3]):
            index = hamiltonian.encode(digits)
            self.assertEqual(hamiltonian.decode(index), digits)


class PauliExpansionTests(unittest.TestCase):
    def test_expansion_reproduces_the_cost_diagonal(self):
        from qiskit.quantum_info import SparsePauliOp

        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        operator = SparsePauliOp.from_list(hamiltonian.pauli_terms())
        diagonal = np.real(operator.to_matrix(sparse=True).diagonal())
        self.assertTrue(np.allclose(diagonal, hamiltonian.cost_table()))

    def test_expansion_uses_the_one_hot_qubit_count(self):
        from qiskit.quantum_info import SparsePauliOp

        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        operator = SparsePauliOp.from_list(hamiltonian.pauli_terms())
        self.assertEqual(operator.num_qubits, hamiltonian.n_qubits)


class DecomposedAnsatzTests(unittest.TestCase):
    """The hardware-decomposable phase separator must equal the dense one."""

    def test_phase_separator_matches_the_diagonal_gate(self):
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Operator

        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        gamma = 0.37
        circuit = QuantumCircuit(hamiltonian.n_qubits)
        hamiltonian.append_phase_separator(circuit, gamma)
        dense = QuantumCircuit(hamiltonian.n_qubits)
        dense.append(hamiltonian.diagonal_gate(gamma), range(hamiltonian.n_qubits))
        self.assertTrue(Operator(circuit).equiv(Operator(dense)))

    def test_preparation_matches_the_one_hot_initial_state(self):
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Statevector

        from qaoa import init_onehot

        hamiltonian = build_hamiltonian(SUB_9X9, 9)
        circuit = QuantumCircuit(hamiltonian.n_qubits)
        hamiltonian.append_preparation(circuit)
        expected = init_onehot(hamiltonian.offsets, hamiltonian.n_qubits)
        state = Statevector(circuit).data
        # equal up to a global phase
        overlap = abs(np.vdot(state, expected))
        self.assertAlmostEqual(overlap, 1.0, places=10)


class DescribeTests(unittest.TestCase):
    def test_describe_mentions_the_formula_and_the_penalties(self):
        text = describe(build_hamiltonian(SUB_9X9, 9))
        self.assertIn("C(z)", text)
        self.assertIn(str(ONEHOT_PENALTY), text)
        self.assertIn(str(CONFLICT), text)

    def test_to_dict_is_json_ready(self):
        import json

        hamiltonian = build_hamiltonian(SUB_4X4, 4)
        payload = hamiltonian.to_dict()
        json.dumps(payload)          # must not raise
        self.assertEqual(payload["n_qubits"], hamiltonian.n_qubits)
        self.assertEqual(len(payload["blocks"]), 2)


class RandomisedSweepTests(unittest.TestCase):
    """Random sub-problems, including sizes the game never ships."""

    def test_random_sub_problems_stay_consistent(self):
        rng = random.Random(11)
        for _ in range(25):
            size = rng.choice((4, 9, 16))
            cell_count = rng.randint(2, 4)
            cells = list(dict.fromkeys(
                (rng.randrange(size), rng.randrange(size)) for _ in range(cell_count)))
            sub = [(cell, sorted(rng.sample(range(1, size + 1), rng.randint(2, 4))))
                   for cell in cells]
            hamiltonian = build_hamiltonian(sub, size)
            table = hamiltonian.cost_table()
            expected = np.array([naive_cost(hamiltonian, i)
                                 for i in range(1 << hamiltonian.n_qubits)])
            self.assertTrue(np.array_equal(table, expected))

            feasible = set(hamiltonian.canonical_states())
            self.assertEqual(set(np.where(table <= 1e-9)[0].tolist()), feasible)


if __name__ == "__main__":
    unittest.main()
