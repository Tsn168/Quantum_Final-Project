# qaoa_hamiltonian.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The cost Hamiltonian for the Hard (9x9) QAOA sub-problem.
#
# QAOA needs one object it can (a) evaluate cheaply for every bitstring,
# (b) turn into a phase-separator circuit, and (c) score a *candidate
# Sudoku assignment* with — so we can say "this board is better than that
# one" before any circuit exists. This module defines that object once and
# every other QAOA file reads it from here.
#
# Encoding (one-hot over candidates)
# ----------------------------------
# A sub-cell with candidate digits {d1..dm} gets m qubits: the |1> qubit
# says which digit was chosen. `m` is small (2..5 in practice) and there
# are no out-of-range codes.
#
# Cost Hamiltonian
# ----------------
#   C(z) = Σ_cells  ONEHOT_PENALTY · [cell c does not have exactly one |1>]
#        + Σ_pairs  CONFLICT · Σ_d [cell i = d AND cell j = d]
#
# Both sub-cells of a pair share a row, column or box (so they constrain
# each other) and `d` runs over their shared candidates. Every term is
# diagonal in the computational basis, which is what makes the problem
# unitary a single exp(-i·γ·C(z)) phase separator.
#
# Why the weights matter
# ----------------------
# ONEHOT_PENALTY > max possible conflicts makes infeasible encodings
# (0 or 2+ digits in one cell) strictly worse than any feasible one. With
# CONFLICT > 0 a feasible assignment with a repeated digit always costs
# more than the true one, so the global minimum of C is exactly the set of
# valid sub-assignments. That ordering is what `verify_hamiltonian.py`
# checks exhaustively.

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

try:                                     # imported as a package (backend)
    from . import sudoku_utils
except ImportError:                      # run as a flat script (quantum/)
    import sudoku_utils


ONEHOT_PENALTY = 10.0    # a cell must have exactly one |1>
CONFLICT = 10.0          # two cells in the same group cannot share a digit


# ── Problem description ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class CellBlock:
    """One sub-cell: its position, its candidate digits, and its qubit block."""

    index: int
    cell: tuple[int, int]
    digits: tuple[int, ...]
    start: int

    @property
    def size(self) -> int:
        return len(self.digits)

    @property
    def qubits(self) -> tuple[int, ...]:
        return tuple(range(self.start, self.start + self.size))


@dataclass(frozen=True)
class Term:
    """One addend of C(z), with the qubits it acts on."""

    kind: str                                  # 'onehot' | 'conflict'
    weight: float
    qubits: tuple[tuple[int, int], ...]        # (block index, bit in block)
    cells: tuple[int, int, int | None]         # (block i, block j or -1, digit or 0)
    description: str

    def label(self) -> str:
        return self.description


@dataclass
class Hamiltonian:
    """
    The cost Hamiltonian of one sub-problem.

    Attributes
    ----------
    blocks : ordered sub-cells; block i owns qubits [start, start + size)
    size : board side (4, 9, 16, ...)
    terms : the addends of C(z)
    n_qubits : total one-hot qubits
    """

    blocks: tuple[CellBlock, ...]
    size: int
    terms: tuple[Term, ...]
    onehot_penalty: float = ONEHOT_PENALTY
    conflict_penalty: float = CONFLICT
    offsets: tuple[tuple[int, int], ...] = field(init=False)

    def __post_init__(self) -> None:
        self.offsets = tuple((block.start, block.size) for block in self.blocks)

    # ── Shape / indexing ─────────────────────────────────────────────────────

    @property
    def n_qubits(self) -> int:
        return sum(block.size for block in self.blocks)

    @property
    def cells(self) -> list[list[int]]:
        return [list(block.cell) for block in self.blocks]

    def block(self, index: int) -> CellBlock:
        return self.blocks[index]

    def qubit_for(self, block_index: int, digit: int) -> int:
        """Absolute qubit index of `digit` in block `block_index`."""
        block = self.blocks[block_index]
        return block.start + block.digits.index(digit)

    # ── Evaluation over bitstrings ───────────────────────────────────────────

    def bit_counts(self) -> np.ndarray:
        """Number of |1> qubits per block for every basis state, shape (2**n, blocks)."""
        states = np.arange(1 << self.n_qubits, dtype=np.int64)
        counts = np.empty((len(states), len(self.blocks)), dtype=np.int16)
        for index, block in enumerate(self.blocks):
            counts[:, index] = 0
            for step in range(block.size):
                counts[:, index] += ((states >> (block.start + step)) & 1).astype(np.int16)
        return counts

    def cost_table(self) -> np.ndarray:
        """
        C(z) for every basis state, indexed by the integer whose bit i is qubit i.

        This is the table the optimizer and the numpy statevector use; the
        circuit built from `pauli_terms()` must reproduce it exactly.
        """
        n_states = 1 << self.n_qubits
        counts = self.bit_counts()
        cost = np.zeros(n_states, dtype=np.float64)
        cost += self.onehot_penalty * (counts != 1).sum(axis=1)

        states = np.arange(n_states, dtype=np.int64)
        for term in self.terms:
            if term.kind != "conflict":
                continue
            (i, bit_i), (j, bit_j) = term.qubits
            qi = self.blocks[i].start + bit_i
            qj = self.blocks[j].start + bit_j
            both = (((states >> qi) & 1) == 1) & (((states >> qj) & 1) == 1)
            cost[both] += term.weight
        return cost

    def is_feasible(self, digits) -> bool:
        """True if `digits` is one legal digit per sub-cell and breaks no rule."""
        return not self.violations(digits)

    def is_canonical(self, index: int) -> bool:
        """
        True if the bitstring `index` is a valid encoding of a legal assignment.

        A *digit list* cannot express "two bits set in one cell", so
        `is_feasible(decode(index))` can be true for a malformed encoding.
        This checks both: exactly one |1> per block and a canonical round-trip
        through decode/encode.
        """
        if any(sum((index >> qubit) & 1 for qubit in block.qubits) != 1
               for block in self.blocks):
            return False
        digits = self.decode(index)
        return self.is_feasible(digits) and self.encode(digits) == index

    def canonical_states(self) -> list[int]:
        """Every bitstring that encodes a legal sub-assignment, in order."""
        return [index for index in range(1 << self.n_qubits) if self.is_canonical(index)]

    def violations(self, digits) -> list[str]:
        """
        Every rule `digits` breaks. Empty list = the sub-assignment is valid.

        `digits[i]` is the digit chosen for sub-cell i. A digit outside the
        cell's candidate set is itself a violation (it cannot be encoded).
        """
        problems = []
        if len(digits) != len(self.blocks):
            return [f"expected {len(self.blocks)} digits, got {len(digits)}"]
        for index, (block, digit) in enumerate(zip(self.blocks, digits)):
            if digit not in block.digits:
                problems.append(
                    f"cell {list(block.cell)}={digit} is not a candidate {list(block.digits)}")
        for i in range(len(self.blocks)):
            for j in range(i + 1, len(self.blocks)):
                if not sudoku_utils.shares_group(self.size, self.blocks[i].cell, self.blocks[j].cell):
                    continue
                if digits[i] == digits[j] and digits[i] in self.blocks[i].digits:
                    problems.append(
                        f"cells {list(self.blocks[i].cell)} and {list(self.blocks[j].cell)} "
                        f"both use {digits[i]}")
        return problems

    def energy(self, digits) -> float:
        """
        C(z) of a *digit assignment* (not a bitstring).

        A digit outside a cell's candidates costs ONEHOT_PENALTY (it cannot be
        encoded at all); every repeated digit inside a shared group costs
        CONFLICT. So `energy(valid) < energy(invalid)` for every pair.
        """
        cost = 0.0
        for block, digit in zip(self.blocks, digits):
            if digit not in block.digits:
                cost += self.onehot_penalty
        for term in self.terms:
            if term.kind != "conflict":
                continue
            i, j, digit = term.cells
            if digits[i] == digit and digits[j] == digit:
                cost += term.weight
        return cost

    def cost_of_bitstring(self, index: int) -> float:
        return float(self.cost_table()[index])

    def decode(self, index: int) -> list[int]:
        """
        Digits for the bitstring `index` (one per sub-cell).

        A block with no |1> decodes as 0; a block with 2+ |1> decodes as the
        lowest set bit's digit. Both are infeasible and `violations()` says so.
        """
        digits = []
        for block in self.blocks:
            chosen = 0
            for step, digit in enumerate(block.digits):
                if (index >> (block.start + step)) & 1:
                    chosen = digit
                    break
            digits.append(chosen)
        return digits

    def encode(self, digits) -> int:
        """Inverse of `decode` for a feasible assignment."""
        index = 0
        for block, digit in zip(self.blocks, digits):
            if digit in block.digits:
                index |= 1 << (block.start + block.digits.index(digit))
        return index

    # ── Operator view ────────────────────────────────────────────────────────

    def pauli_terms(self, tolerance: float = 1e-9) -> list[tuple[str, float]]:
        """
        C(z) expanded in Pauli-Z strings, Qiskit label convention.

        Because C is diagonal, C = Σ_S c_S · Π_{i∈S} Z_i with
        c_S = 2^-n Σ_z C(z) (-1)^popcount(z & S). The Walsh-Hadamard
        transform computes every c_S at once. Label character i is qubit
        n-1-i, exactly as Qiskit writes it.
        """
        n = self.n_qubits
        table = self.cost_table()
        coefficients = _fast_walsh_hadamard(table)

        terms: list[tuple[str, float]] = []
        for mask, coefficient in enumerate(coefficients):
            if abs(coefficient) <= tolerance:
                continue
            label = "".join(
                "Z" if (mask >> (n - 1 - qubit)) & 1 else "I" for qubit in range(n)
            )
            terms.append((label, float(coefficient)))
        return terms

    def diagonal_gate(self, gamma: float):
        """DiagonalGate exp(-i·γ·C(z)): one dense matrix, ideal simulation only."""
        from qiskit.circuit.library import DiagonalGate

        return DiagonalGate(np.exp(-1j * gamma * self.cost_table()))

    def append_phase_separator(self, circuit, gamma: float) -> None:
        """
        Append exp(-i·γ·C(z)) to `circuit` as hardware-decomposable gates.

        A DiagonalGate is opaque to a noise model: Aer applies it as one
        perfect matrix and noise never touches the inside, so a “noisy” run
        would silently be ideal. Expanding the same operator into Z-rotations
        around CX ladders gives the identical unitary with real gates that
        pick up gate errors — which is what Experiments 2 and 3 need.
        """
        for label, coefficient in self.pauli_terms():
            targets = [index for index, char in enumerate(reversed(label)) if char == "Z"]
            if not targets:
                continue                      # identity term: a global phase
            if len(targets) == 1:
                circuit.rz(2.0 * gamma * coefficient, targets[0])
                continue
            *controls, target = targets
            for control in controls:
                circuit.cx(control, target)
            circuit.rz(2.0 * gamma * coefficient, target)
            for control in reversed(controls):
                circuit.cx(control, target)

    def append_preparation(self, circuit) -> None:
        """
        Prepare the QAOA initial state on `circuit` as gates.

        The ansatz starts in a product of per-cell W states (one |1> per
        block, uniformly): a uniform superposition over the valid one-hot
        subspace. ``QuantumCircuit.initialize`` would need a 2^n statevector
        and would not decompose for a noisy run; this recursive construction
        uses only RY/CRY/CNOT/X and gives the same state.
        """
        from math import acos, sqrt

        for block in self.blocks:
            qubits = block.qubits
            if len(qubits) == 1:
                circuit.x(qubits[0])
                continue
            circuit.x(qubits[0])
            for step in range(1, len(qubits)):
                theta = 2.0 * acos(sqrt(1.0 / (len(qubits) - step + 1)))
                circuit.cry(theta, qubits[step - 1], qubits[step])
                circuit.cx(qubits[step], qubits[step - 1])

    def global_energy_range(self) -> tuple[float, float]:
        table = self.cost_table()
        return float(table.min()), float(table.max())

    def to_dict(self) -> dict:
        """JSON-ready description (used by the experiments' reports)."""
        return {
            "size": self.size,
            "n_qubits": self.n_qubits,
            "blocks": [
                {"cell": list(block.cell), "candidates": list(block.digits), "start": block.start}
                for block in self.blocks
            ],
            "terms": [
                {
                    "kind": term.kind,
                    "weight": term.weight,
                    "qubits": [list(q) for q in term.qubits],
                    "cells": list(term.cells),
                    "description": term.description,
                }
                for term in self.terms
            ],
            "onehot_penalty": self.onehot_penalty,
            "conflict_penalty": self.conflict_penalty,
        }


def _fast_walsh_hadamard(values: np.ndarray) -> np.ndarray:
    """(1/2^n)·H⊗n · values, i.e. every diagonal Pauli coefficient at once."""
    n = int(round(np.log2(len(values))))
    work = np.array(values, dtype=np.float64)
    step = 1
    for _ in range(n):
        view = work.reshape(-1, 2 * step)
        left = view[:, :step].copy()
        right = view[:, step:].copy()
        view[:, :step] = left + right
        view[:, step:] = left - right
        step *= 2
    return work / len(values)


# ── Construction ─────────────────────────────────────────────────────────────

def build_hamiltonian(sub, size: int, onehot_penalty: float = ONEHOT_PENALTY,
                      conflict_penalty: float = CONFLICT) -> Hamiltonian:
    """
    Build the cost Hamiltonian for a sub-problem.

    `sub` is the [(cell, candidates), ...] list produced by
    `qaoa.select_sub_problem`: each cell with the digits it can still take.
    """
    blocks: list[CellBlock] = []
    start = 0
    for index, (cell, candidates) in enumerate(sub):
        digits = tuple(sorted(candidates))
        if not digits:
            raise ValueError(f"sub-cell {cell} has no candidates to encode")
        blocks.append(CellBlock(index, tuple(cell), digits, start))
        start += len(digits)
    if not blocks:
        raise ValueError("a Hamiltonian needs at least one sub-cell")

    terms: list[Term] = []
    for block in blocks:
        terms.append(Term(
            kind="onehot",
            weight=onehot_penalty,
            qubits=tuple((block.index, bit) for bit in range(block.size)),
            cells=(block.index, -1, None),
            description=(
                f"cells {list(block.cell)}: exactly one of "
                f"{list(block.digits)} (qubits {list(block.qubits)})"
            ),
        ))

    for left, right in combinations(blocks, 2):
        if not sudoku_utils.shares_group(size, left.cell, right.cell):
            continue
        shared = sorted(set(left.digits) & set(right.digits))
        for digit in shared:
            bit_left = left.digits.index(digit)
            bit_right = right.digits.index(digit)
            terms.append(Term(
                kind="conflict",
                weight=conflict_penalty,
                qubits=((left.index, bit_left), (right.index, bit_right)),
                cells=(left.index, right.index, digit),
                description=(
                    f"cells {list(left.cell)} and {list(right.cell)}: "
                    f"not both {digit} (qubits "
                    f"{left.start + bit_left}, {right.start + bit_right})"
                ),
            ))

    return Hamiltonian(
        blocks=tuple(blocks),
        size=size,
        terms=tuple(terms),
        onehot_penalty=onehot_penalty,
        conflict_penalty=conflict_penalty,
    )


def describe(hamiltonian: Hamiltonian, limit: int = 12) -> str:
    """Human-readable summary; `limit` caps how many terms are printed."""
    lines = [
        f"QAOA cost Hamiltonian — {len(hamiltonian.blocks)} sub-cells, "
        f"{hamiltonian.n_qubits} qubits, {len(hamiltonian.terms)} terms "
        f"(ONEHOT_PENALTY={hamiltonian.onehot_penalty}, "
        f"CONFLICT={hamiltonian.conflict_penalty})",
        "  C(z) = Σ_cells P·[not exactly one] + Σ_pairs W·[same digit]",
    ]
    for term in hamiltonian.terms[:limit]:
        lines.append(f"    {term.kind:<8} w={term.weight:<5g} {term.description}")
    if len(hamiltonian.terms) > limit:
        lines.append(f"    ... {len(hamiltonian.terms) - limit} more terms")
    return "\n".join(lines)


if __name__ == "__main__":
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from backend.puzzle_generator import generate_puzzle

    try:
        from .qaoa import select_sub_problem
    except ImportError:
        from qaoa import select_sub_problem

    puzzle = generate_puzzle("hard")["givens"]
    sub = select_sub_problem(puzzle)
    ham = build_hamiltonian(sub, len(puzzle))
    print(describe(ham))
    print(f"\nPauli terms ({len(ham.pauli_terms())}):")
    for label, coefficient in ham.pauli_terms()[:10]:
        print(f"  {coefficient:+.3f} · {label}")
