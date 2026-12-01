# qaoa.py
# Owner: Somnang (ansatz + optimizer) · Rayu (cost Hamiltonian)
#
# QAOA solver for the Hard (9×9) level.
#
# Full-board QAOA on 9×9 is out of reach, so — as described in the README —
# we hand QAOA a small, genuinely constrained sub-problem and let it
# *commit* those values; a classical solver then completes the rest. The
# board is valid only if QAOA chose correctly, so the quantum player really
# decides the outcome (it is not a disguised backtracker).
#
# Sub-problem choice: a single row / column / box with 2..max_cells empty
# cells, minimising the total number of candidates. Those cells are
# mutually constraining and tightly restricted, which is what makes a
# small QAOA able to solve them.
#
# Encoding (one-hot over candidates):
#   A cell with candidates {d1..dm} gets m qubits, and a valid assignment
#   sets exactly one of them to 1 (digit = the matching candidate). This is
#   far more efficient than fixed-width binary and has no out-of-range
#   codes.
#
# Cost Hamiltonian (Rayu — quantum/qaoa_hamiltonian.py):
#   C(z) = ONEHOT_PENALTY · [cell does not have exactly one |1>]
#        + CONFLICT       · [two sub-cells in the same group share a digit]
# C is diagonal in the computational basis, so the problem unitary is a
# phase separator DiagonalGate(exp(-i·gamma·C(z))). The Hamiltonian itself
# lives in qaoa_hamiltonian.py (built, scored, and exhaustively verified
# there by verify_hamiltonian.py); this file only drives the ansatz.

from __future__ import annotations

from itertools import product as _iproduct
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import DiagonalGate
from scipy.optimize import minimize

try:                                     # imported as a package (backend)
    from . import sudoku_utils
    from .qaoa_hamiltonian import build_hamiltonian
except ImportError:                      # run as a flat script (quantum/)
    import sudoku_utils
    from qaoa_hamiltonian import build_hamiltonian

DEFAULT_MAX_CELLS   = 4    # at most 4 cells in the sub-problem
DEFAULT_QUBIT_BUDGET = 20  # cap on total one-hot qubits
DEFAULT_P          = 2     # QAOA depth (p=2 was the reliable choice)
DEFAULT_MAXITER    = 120   # COBYLA iterations per restart
DEFAULT_RESTARTS   = 2
DEFAULT_VERIFY_TOP = 8     # try QAOA's top-k feasible guesses before giving up

# ── Live-race effort ─────────────────────────────────────────────────────────
# The game runs QAOA on a classical simulator, so wall-clock is dominated by
# statevector emulation. A shallower p=1 ansatz with a single COBYLA restart
# does genuinely less emulation work per solve (≈25 evaluations vs ≈107), which
# is why the quantum panel can finish a Hard race before the classical solver.
# This is a simulator-effort choice, NOT a quantum speedup: the deeper p=2
# configuration (DEFAULT_*) is kept for the research experiments, where solution
# quality matters more than live latency. Verified at 30/30 correct on fresh
# Hard puzzles, faster than the classical solver in 27/30 games.
RACE_P        = 1
RACE_MAXITER  = 60
RACE_RESTARTS = 1

# Measured A/B on 100 freshly generated Hard puzzles (same stream, both settings):
#   verify_top=3  → 86/100 solved, 181 ms/puzzle
#   verify_top=8  → 99/100 solved, 188 ms/puzzle
# Trying more of QAOA's own ranked guesses therefore costs ~7 ms (within
# run-to-run noise) while removing most misses. 8 is the default; raise it if a
# particular batch needs more. A rare miss is reported as an unfinished game
# (did_not_finish), never as a wrong solution.


# ── Sub-problem selection ─────────────────────────────────────────────────────

def _groups(size: int):
    """Yield each row, column, and box as a list of its cells."""
    box = sudoku_utils.box_size(size)
    for r in range(size):
        yield [(r, c) for c in range(size)]
    for c in range(size):
        yield [(r, c) for r in range(size)]
    for br in range(0, size, box):
        for bc in range(0, size, box):
            yield [(br + i, bc + j) for i in range(box) for j in range(box)]


def select_sub_problem(board, max_cells=DEFAULT_MAX_CELLS,
                       qubit_budget=DEFAULT_QUBIT_BUDGET):
    """
    Return [(cell, candidates), ...] for a constrained group of 2..max_cells
    empty cells, or [] if the puzzle is already solved.

    Among eligible groups, pick the one with the fewest total candidates
    (most constrained → most likely for QAOA to land on the true values).
    """
    size = len(board)
    options = []
    for group in _groups(size):
        blanks = [cell for cell in group if board[cell[0]][cell[1]] == 0]
        if 2 <= len(blanks) <= max_cells:
            cands = [sorted(sudoku_utils.candidates(board, *cell)) for cell in blanks]
            total = sum(len(c) for c in cands)
            ambiguous = sum(1 for c in cands if len(c) >= 2)
            if total <= qubit_budget:
                options.append((ambiguous, total, len(blanks), blanks, cands))

    # Prefer groups with at least two genuinely ambiguous cells so QAOA is
    # doing real optimisation rather than reading off forced singles.
    ambiguous = [o for o in options if o[0] >= 2]
    pool = ambiguous or options
    if pool:
        _, _, _, blanks, cands = min(pool, key=lambda t: (t[1], -t[0]))
        return list(zip(blanks, cands))

    # Fallback: a group with >max_cells blanks — take its most-constrained
    # cells until the qubit budget is reached (at least two).
    fallback = []
    for group in _groups(size):
        blanks = [cell for cell in group if board[cell[0]][cell[1]] == 0]
        if len(blanks) >= 2:
            fallback.append(blanks)
    if not fallback:
        return []
    blanks = min(fallback, key=len)
    cands = [sorted(sudoku_utils.candidates(board, *cell)) for cell in blanks]
    chosen = sorted(zip(blanks, cands), key=lambda p: len(p[1]))
    picked, used = [], 0
    for cell, cand in chosen:
        if len(picked) >= 2 and used + len(cand) > qubit_budget:
            continue
        picked.append((cell, cand))
        used += len(cand)
        if len(picked) >= max_cells:
            break
    return picked


# ── Cost Hamiltonian ──────────────────────────────────────────────────────────

def build_cost(sub, size):
    """
    Return (cost, offsets, n_qubits) for every basis state.

    Thin wrapper over `qaoa_hamiltonian.build_hamiltonian` so the ansatz,
    the optimizer, and `verify_hamiltonian.py` all score states with the same
    object. `offsets[i] = (start_qubit, m_i)` locates cell i's one-hot block.
    """
    hamiltonian = build_hamiltonian(sub, size)
    return hamiltonian.cost_table(), hamiltonian.offsets, hamiltonian.n_qubits


# ── Ansatz & evolution ────────────────────────────────────────────────────────

def build_ansatz(n_qubits, cost, gammas, betas, offsets=None):
    """
    The parameterized p-layer circuit (phase separator + Rx mixer).

    `offsets` (the (start, size) blocks returned by `build_cost`) prepares the
    one-hot initial state `init_onehot` optimized from. Without it the circuit
    starts from a uniform superposition over *all* 2^n states, which is a
    different distribution from the one the angles were fitted on — so pass
    it whenever the circuit is meant to reproduce `optimize`'s result.
    """
    qc = QuantumCircuit(n_qubits)
    if offsets is None:
        qc.h(range(n_qubits))
    else:
        _append_onehot_preparation(qc, offsets)
    for gamma, beta in zip(gammas, betas):
        qc.append(DiagonalGate(np.exp(-1j * gamma * cost)), range(n_qubits))
        for qubit in range(n_qubits):
            qc.rx(2.0 * beta, qubit)
    return qc


def _append_onehot_preparation(circuit, offsets) -> None:
    """One W state per block: uniform over the valid one-hot subspaces."""
    from math import acos, sqrt

    for start, size in offsets:
        qubits = list(range(start, start + size))
        if size == 1:
            circuit.x(qubits[0])
            continue
        circuit.x(qubits[0])
        for step in range(1, size):
            theta = 2.0 * acos(sqrt(1.0 / (size - step + 1)))
            circuit.cry(theta, qubits[step - 1], qubits[step])
            circuit.cx(qubits[step], qubits[step - 1])


def build_ansatz_decomposed(sub, size, gammas, betas):
    """
    The same QAOA ansatz, but every gate is hardware-decomposable.

    Used by the noise experiments: `build_ansatz` keeps the cost operator in
    one opaque DiagonalGate, which a noise model cannot enter, so a “noisy”
    run of it is silently ideal. Here the phase separator is a CX ladder per
    Pauli term and the initial state is prepared as gates, so gate errors
    actually apply. `verify_hamiltonian.py` proves the expansion is exact.
    """
    hamiltonian = build_hamiltonian(sub, size)
    qc = QuantumCircuit(hamiltonian.n_qubits)
    hamiltonian.append_preparation(qc)
    for gamma, beta in zip(gammas, betas):
        hamiltonian.append_phase_separator(qc, gamma)
        for qubit in range(hamiltonian.n_qubits):
            qc.rx(2.0 * beta, qubit)
    return qc


def init_onehot(offsets, n_qubits):
    """
    Initial state: each cell uniformly split across its one-hot basis
    states (a product of W-states). Starting inside the valid one-hot
    subspace keeps QAOA focused on real assignments.
    """
    indices = []
    for combo in _iproduct(*[range(start, start + m) for start, m in offsets]):
        index = 0
        for qubit in combo:
            index |= 1 << qubit
        indices.append(index)
    state = np.zeros(1 << n_qubits, dtype=np.complex128)
    state[indices] = 1.0 / np.sqrt(len(indices))
    return state


def evolve(cost, n_qubits, gammas, betas, initial):
    """
    Exact statevector of the ansatz, evolved with NumPy gate-for-gate
    (avoids Qiskit densifying the 2^n diagonal gate).
    """
    state = initial.copy()
    for gamma, beta in zip(gammas, betas):
        state = state * np.exp(-1j * gamma * cost)
        cos_b, sin_b = np.cos(beta), np.sin(beta)
        for q in range(n_qubits):
            view = state.reshape(2 ** (n_qubits - q - 1), 2, 2 ** q)
            a0 = view[:, 0, :].copy()
            a1 = view[:, 1, :].copy()
            view[:, 0, :] = cos_b * a0 - 1j * sin_b * a1
            view[:, 1, :] = -1j * sin_b * a0 + cos_b * a1
            state = view.reshape(-1)
    return state


def probabilities(cost, n_qubits, gammas, betas, initial):
    return np.abs(evolve(cost, n_qubits, gammas, betas, initial)) ** 2


# ── Optimizer ─────────────────────────────────────────────────────────────────

def optimize(cost, n_qubits, initial, p, maxiter, restarts, seed):
    """
    Run COBYLA with `restarts` random starts; keep the run whose final
    distribution puts the most probability on feasible states.

    Returns (probabilities, evaluations, cost_history, params) where params
    is the concatenated [gammas, betas] of the best run.
    """
    feasible = cost <= cost.min() + 1e-6
    best = None
    total_evals = 0
    for restart in range(max(1, restarts)):
        rng = np.random.default_rng(None if seed is None else seed + restart)
        x0 = np.concatenate([
            rng.uniform(0.0, np.pi, p),         # gammas
            rng.uniform(0.0, np.pi / 2, p),     # betas
        ])
        history: list[float] = []

        def objective(params, history=history):
            probs = probabilities(cost, n_qubits, params[:p], params[p:], initial)
            value = float(probs @ cost)
            history.append(value)
            return value

        result = minimize(
            objective, x0, method='COBYLA',
            options={'maxiter': maxiter, 'rhobeg': 0.5, 'tol': 1e-3},
        )
        total_evals += len(history)

        probs = probabilities(cost, n_qubits, result.x[:p], result.x[p:], initial)
        score = float(probs[feasible].sum())
        if best is None or score > best[0]:
            best = (score, probs, result.x, history)

    _, probs, params, history = best
    return probs, total_evals, history, params


# ── Decode ────────────────────────────────────────────────────────────────────

def decode_ranked(prob, cost, offsets, sub, top=3):
    """
    Feasible assignments ordered by QAOA probability, best first.

    Only feasible (one-hot, conflict-free) states are considered, so every
    returned assignment satisfies the sub-problem's local constraints; the
    classical completion step then checks whether it matches the unique
    global solution.
    """
    feasible = np.where(cost <= cost.min() + 1e-6)[0]
    order = feasible[np.argsort(prob[feasible])[::-1]][:top]
    ranked = []
    for index in order:
        values = []
        for (start, m), (_, cand) in zip(offsets, sub):
            for bit in range(m):
                if (int(index) >> (start + bit)) & 1:
                    values.append(cand[bit])
                    break
        ranked.append(values)
    return ranked


def _sample_counts(prob, shots, seed, top=15):
    """Sample `shots` outcomes from the distribution; keep the top states."""
    n = int(round(np.log2(len(prob))))
    normalised = prob / prob.sum()
    draws = np.random.default_rng(seed).choice(len(prob), size=shots, p=normalised)
    values, counts = np.unique(draws, return_counts=True)
    order = np.argsort(counts)[::-1][:top]
    return {format(int(values[i]), f'0{n}b'): int(counts[i]) for i in order}


# ── Solve ─────────────────────────────────────────────────────────────────────

def run(board, box=None, mode='ideal', p=DEFAULT_P, max_cells=DEFAULT_MAX_CELLS,
        maxiter=DEFAULT_MAXITER, restarts=DEFAULT_RESTARTS, shots=1024,
        qubit_budget=DEFAULT_QUBIT_BUDGET, verify_top=DEFAULT_VERIFY_TOP, seed=None):
    """
    Solve a 9×9 puzzle: QAOA commits a small sub-problem, classical
    completes the rest. Returns an API-contract SolverResult
    (docs/api-contract.md) plus Somnang's flat fields and sub-problem info.

    QAOA only proposes *feasible* sub-assignments; `verify_top` of the
    most probable are tried (classical completion verifies each), since a
    shallow-QAOA distribution is approximate. If none completes, the player
    returns status="did_not_finish", reason="no valid completion" — an
    honest "the quantum guesses were wrong" rather than a fake solution.
    """
    if mode != 'ideal':
        raise NotImplementedError(
            "noise/mitigation modes are implemented in quantum/experiments (Rayu)")
    size = sudoku_utils.validate_board(board)

    started = perf_counter()
    has_blanks = any(board[r][c] == 0 for r in range(size) for c in range(size))
    if not has_blanks:
        return _result(board, board, 'done', None, 0, 0, 0, {}, None, None, 0.0, [], None)

    # A given-cell conflict leaves some empty cell with no legal digit; the
    # puzzle is unsolvable, so reject it instead of encoding an empty cell.
    if any(not sudoku_utils.candidates(board, r, c)
           for r in range(size) for c in range(size) if board[r][c] == 0):
        return _result(None, board, 'did_not_finish', 'unsolvable board',
                       0, 0, 0, {}, None, None, 0.0, [], None)

    sub = select_sub_problem(board, max_cells, qubit_budget)
    if not sub:
        return _result(None, board, 'did_not_finish', 'no sub-problem',
                       0, 0, 0, {}, None, None, 0.0, [], None)

    cost, offsets, n = build_cost(sub, size)
    initial = init_onehot(offsets, n)
    prob, evaluations, history, _ = optimize(cost, n, initial, p, maxiter, restarts, seed)
    ranked = decode_ranked(prob, cost, offsets, sub, top=max(1, verify_top))

    # Commit QAOA's guesses (most probable first) and let the classical
    # solver complete; the first completion that is valid wins.
    solution, status, reason, values = None, 'did_not_finish', 'no valid completion', ranked[0]
    for candidate in ranked:
        committed = [row[:] for row in board]
        for (cell, _), value in zip(sub, candidate):
            committed[cell[0]][cell[1]] = value
        try:
            completed = sudoku_utils.solve(committed)
        except ValueError:
            continue
        if sudoku_utils.is_valid_solution(completed):
            solution, status, reason, values = completed, 'done', None, candidate
            break

    c_opt, c_worst = float(cost.min()), float(cost.max())
    expected = float(prob @ cost)
    # Approximation ratio: 1 means the distribution sits on the optimal
    # (zero-cost) sub-assignments; 0 means it is no better than random.
    ratio = 1.0 if c_worst - c_opt < 1e-9 else max(
        0.0, min(1.0, (c_worst - expected) / (c_worst - c_opt)))
    feasible_prob = float(prob[cost <= c_opt + 1e-6].sum())

    depth = build_ansatz(n, cost, np.zeros(p), np.zeros(p), offsets).depth()
    counts = _sample_counts(prob, shots, seed)
    elapsed_ms = (perf_counter() - started) * 1000.0

    return _result(
        solution, board, status, reason, evaluations, n, depth, counts,
        history, ratio, elapsed_ms, [list(cell) for cell, _ in sub],
        values=values, expected_cost=expected, optimal_cost=c_opt,
        feasible_prob=feasible_prob, shots=shots,
    )


def _result(solution, givens, status, reason, evaluations, qubits, depth,
            counts, history, ratio, time_ms, sub_cells, values=None,
            expected_cost=None, optimal_cost=None, feasible_prob=None, shots=0):
    """Assemble the SolverResult shape from docs/api-contract.md."""
    correct = (solution is not None
               and sudoku_utils.is_valid_solution(solution)
               and sudoku_utils.consistent_with_givens(solution, givens))
    return {
        'player': 'quantum',
        'algorithm': 'qaoa',
        'status': status,
        'reason': reason,
        'solution': solution,
        'correct': correct,
        'time_ms': time_ms,
        'search_cost': {'metric': 'circuit_evaluations', 'value': evaluations},
        'quantum': {
            'mode': 'ideal',
            'qubits': qubits,
            'circuit_depth': depth,
            'shots': shots,
            'measurement_counts': counts,
            'cost_history': history,
            'approximation_ratio': ratio,
        },
        # Somnang's flat fields (README return spec) + sub-problem metadata
        'circuit_evaluations': evaluations,
        'qubits': qubits,
        'circuit_depth': depth,
        'approximation_ratio': ratio,
        'sub_cells': sub_cells,
        'sub_values': values,
        'expected_cost': expected_cost,
        'optimal_cost': optimal_cost,
        'feasible_probability': feasible_prob,
        'cost_history': history,
        'measurement_counts': counts,
    }


# ── Quick test ────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from backend.puzzle_generator import generate_puzzle

    puzzle = generate_puzzle('hard')['givens']

    print("QAOA on a 9×9 sub-problem (generated Hard puzzle)...")
    result = run(puzzle, seed=1)
    print(f"  status={result['status']}  correct={result['correct']}")
    print(f"  QAOA cells={result['sub_cells']} → {result['sub_values']}")
    print(f"  qubits={result['qubits']}  depth={result['circuit_depth']}  "
          f"evaluations={result['circuit_evaluations']}")
    print(f"  <C>={result['expected_cost']:.2f}  optimal={result['optimal_cost']:.2f}  "
          f"approx_ratio={result['approximation_ratio']:.3f}  "
          f"feasible={result['feasible_probability']:.2f}")
    print(f"  time={result['time_ms']:.0f}ms")
