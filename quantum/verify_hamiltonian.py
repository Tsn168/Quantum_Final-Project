# verify_hamiltonian.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Proof that the QAOA cost Hamiltonian is correct *before* the ansatz is
# plugged in. Nothing here depends on QAOA angles or an optimizer; it only
# checks the scoring function C(z).
#
# What is checked (every check is exhaustive over all 2^n basis states):
#
#   A. Structure — every sub-cell has exactly one one-hot term; every pair
#      of sub-cells that share a row/column/box gets one conflict term per
#      shared candidate; qubit blocks do not overlap.
#   B. C(z) is built from its terms — an independent, deliberately naive
#      loop over the term list reproduces the vectorized cost table.
#   C. Valid boards score lower than invalid ones —
#        min C(z) = 0, reached by exactly the feasible states,
#        every infeasible state costs more than every valid one, and the
#        published generator's answer is one of the zero-cost states.
#   D. energy(digits) agrees with C(encode(digits)) — so any *board* (not
#      just a bitstring) can be scored, which is what "valid scores lower
#      than invalid" means in board terms.
#   E. The Pauli-Z expansion reproduces C exactly (diagonal of the operator
#      equals the cost table) — this is what lets the ansatz evolve exp(-iγC).
#
# Usage:  python verify_hamiltonian.py [puzzles-per-level] [seed]

import math
import os
import random
import sys
from itertools import product

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from qaoa import select_sub_problem                       # noqa: E402
from qaoa_hamiltonian import build_hamiltonian            # noqa: E402

from backend.puzzle_generator import generate_puzzle       # noqa: E402


class Checks:
    def __init__(self) -> None:
        self.passed = 0
        self.failed: list[str] = []

    def check(self, condition, message: str) -> None:
        if condition:
            self.passed += 1
        else:
            self.failed.append(message)


# ── Independent scorer (does not reuse the vectorized table) ─────────────────

def naive_cost(hamiltonian, index: int) -> float:
    """C(z) computed term by term, straight from the term list."""
    total = 0.0
    for term in hamiltonian.terms:
        if term.kind == "onehot":
            block = hamiltonian.blocks[term.cells[0]]
            bits = [(index >> qubit) & 1 for qubit in block.qubits]
            total += term.weight * (1 if sum(bits) != 1 else 0)
        else:
            i, j, _ = term.cells
            qi = hamiltonian.qubit_for(i, hamiltonian.blocks[i].digits[term.qubits[0][1]])
            qj = hamiltonian.qubit_for(j, hamiltonian.blocks[j].digits[term.qubits[1][1]])
            total += term.weight * (1 if ((index >> qi) & 1) and ((index >> qj) & 1) else 0)
    return total


def check_structure(hamiltonian, checks: Checks) -> None:
    """A. every cell one-hot, every shared pair one term per shared digit."""
    blocks = hamiltonian.blocks
    onehot = [term for term in hamiltonian.terms if term.kind == "onehot"]
    checks.check(len(onehot) == len(blocks),
                 f"one one-hot term per sub-cell ({len(onehot)} vs {len(blocks)})")

    owned = []
    for block in blocks:
        owned.extend(block.qubits)
    checks.check(len(owned) == len(set(owned)) == hamiltonian.n_qubits,
                 "one-hot qubit blocks do not overlap")
    checks.check(sorted(owned) == list(range(hamiltonian.n_qubits)),
                 "qubit indices are contiguous from 0")

    conflicts = [term for term in hamiltonian.terms if term.kind == "conflict"]
    expected = 0
    for left in blocks:
        for right in blocks:
            if left.index >= right.index:
                continue
            size = hamiltonian.size
            same_row = left.cell[0] == right.cell[0]
            same_col = left.cell[1] == right.cell[1]
            box = math.isqrt(size)
            same_box = ((left.cell[0] // box) == (right.cell[0] // box)
                        and (left.cell[1] // box) == (right.cell[1] // box))
            if same_row or same_col or same_box:
                expected += len(set(left.digits) & set(right.digits))
    checks.check(len(conflicts) == expected,
                 f"conflict terms cover every shared candidate ({len(conflicts)} vs {expected})")

    for term in conflicts:
        i, j, digit = term.cells
        checks.check(digit in blocks[i].digits and digit in blocks[j].digits,
                     f"conflict term {digit} is a candidate of both cells")


def check_cost_table(hamiltonian, answer, checks: Checks, label: str) -> None:
    """B/C/D. Table equals its terms, minimum is 0, only feasible states reach it."""
    table = hamiltonian.cost_table()
    n = hamiltonian.n_qubits
    checks.check(len(table) == 1 << n, f"{label}: one cost per basis state")

    naive = np.array([naive_cost(hamiltonian, index) for index in range(1 << n)])
    checks.check(np.array_equal(table, naive),
                 f"{label}: vectorized C(z) equals the term-by-term score")

    minimum = float(table.min())
    at_minimum = set(np.where(table <= minimum + 1e-9)[0].tolist())
    feasible = set(hamiltonian.canonical_states())
    checks.check(minimum == 0.0, f"{label}: the minimum cost is 0 (got {minimum})")
    checks.check(at_minimum == feasible,
                 f"{label}: exactly the valid states reach the minimum "
                 f"({len(at_minimum)} at min, {len(feasible)} valid)")

    invalid = [index for index in range(1 << n) if index not in feasible]
    if invalid:
        checks.check(float(table[invalid].min()) > minimum,
                     f"{label}: every invalid state scores worse than a valid one")

    # D. board-level scoring agrees with the bitstring table
    for digits in product(*[block.digits for block in hamiltonian.blocks]):
        index = hamiltonian.encode(digits)
        checks.check(abs(hamiltonian.energy(list(digits)) - table[index]) < 1e-9,
                     f"{label}: energy({list(digits)}) matches C(bitstring)")

    # the generator's answer must be a zero-cost state
    digits = [answer[r][c] for r, c in hamiltonian.cells]
    checks.check(hamiltonian.is_feasible(digits),
                 f"{label}: the puzzle's true answer is a valid sub-assignment")
    checks.check(hamiltonian.energy(digits) == minimum,
                 f"{label}: the true answer has cost {minimum}")


def check_pauli(hamiltonian, checks: Checks, label: str) -> None:
    """E. the Pauli-Z expansion's diagonal equals the cost table."""
    from qiskit.quantum_info import SparsePauliOp

    terms = hamiltonian.pauli_terms()
    operator = SparsePauliOp.from_list(terms)
    diagonal = np.real(operator.to_matrix(sparse=True).diagonal())
    table = hamiltonian.cost_table()
    checks.check(np.allclose(diagonal, table),
                 f"{label}: Pauli expansion reproduces C(z) exactly")
    checks.check(operator.num_qubits == hamiltonian.n_qubits,
                 f"{label}: Pauli operator uses the one-hot qubit count")


# ── Synthetic sub-problems (sizes the game does not ship) ────────────────────

def synthetic_sub(size: int, rng: random.Random, max_cells: int = 4):
    """A sub-problem with overlapping rows/boxes, to test the general rules."""
    box = math.isqrt(size)
    cells = [(rng.randrange(size), rng.randrange(size)) for _ in range(max_cells)]
    cells = list(dict.fromkeys(cells)) or [(0, 0)]
    sub = []
    for cell in cells:
        count = rng.randint(2, min(4, size))
        sub.append((cell, sorted(rng.sample(range(1, size + 1), count))))
    _ = box
    return sub


# ── Main ────────────────────────────────────────────────────────────────────

def main(n_puzzles: int = 6, seed: int = 0) -> bool:
    random.seed(seed)
    np.random.seed(seed)
    checks = Checks()

    print("=" * 72)
    print("QAOA cost Hamiltonian verification (exhaustive over all 2^n states)")
    print("=" * 72)

    for trial in range(n_puzzles):
        puzzle = generate_puzzle("hard")
        sub = select_sub_problem(puzzle["givens"])
        if not sub:
            continue
        hamiltonian = build_hamiltonian(sub, len(puzzle["givens"]))
        label = f"hard#{trial + 1} ({hamiltonian.n_qubits}q)"
        check_structure(hamiltonian, checks)
        check_cost_table(hamiltonian, puzzle["solution"], checks, label)
        check_pauli(hamiltonian, checks, label)
        print(f"  {label:<20} cells={hamiltonian.cells} "
              f"terms={len(hamiltonian.terms):>3} "
              f"<C>={np.mean(hamiltonian.cost_table()):.2f}")

    # Generality: the same checks on 4x4 and 16x16 sub-problems.
    for size in (4, 9, 16):
        sub = synthetic_sub(size, random)
        hamiltonian = build_hamiltonian(sub, size)
        label = f"synthetic {size}x{size}"
        check_structure(hamiltonian, checks)
        # synthetic sub-cells are not from a real puzzle: compare against the
        # table itself rather than a generator answer.
        table = hamiltonian.cost_table()
        naive = np.array([naive_cost(hamiltonian, index) for index in range(1 << hamiltonian.n_qubits)])
        checks.check(np.array_equal(table, naive), f"{label}: C(z) equals terms")
        checks.check(set(np.where(table <= 1e-9)[0].tolist())
                     == set(hamiltonian.canonical_states()),
                     f"{label}: minimum reached by exactly the valid states")
        print(f"  {label:<20} cells={hamiltonian.cells} "
              f"terms={len(hamiltonian.terms):>3} n={hamiltonian.n_qubits}q")

    print("\n" + "=" * 72)
    print(f"RESULT: {checks.passed} checks passed, {len(checks.failed)} failed")
    if checks.failed:
        for message in checks.failed[:20]:
            print(f"  ❌ {message}")
        print("❌ HAMILTONIAN VERIFICATION FAILED")
        return False
    print("✅ Hamiltonian verified: valid boards score lower than invalid ones")
    return True


if __name__ == "__main__":
    puzzles = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    sys.exit(0 if main(puzzles, seed) else 1)
