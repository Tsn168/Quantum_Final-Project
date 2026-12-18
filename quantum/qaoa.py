# qaoa.py
# Owner: Somnang (ansatz + optimizer) · Rayu (cost Hamiltonian)
#
# QAOA solver for the Hard (9×9) level.
#
# Full-board QAOA on 9×9 is out of reach, so `run` uses iterative QAOA: it
# solves the board one small sub-problem at a time (at most
# STEP_QUBIT_BUDGET qubits), commits digits read from QAOA's measurements,
# and moves on. No classical solver fills any cell. If a commit was wrong
# (some empty cell is left with no candidates), the board restarts from the
# givens; after the attempt cap it reports did_not_finish.
#
# Step choice (`select_step_cells`): cells with one candidate first; when
# there are none, a whole row / column / box that fits the budget, then the
# most constrained cells coupled to it. Commit (`choose_commit`): the cells
# whose digit agrees across every feasible measured sample.
#
# `select_sub_problem` (a single row / column / box with 2..max_cells
# blanks) is still used by the research experiments.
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

try:                                     # imported as a package (backend)
    from . import sudoku_utils
    from .qaoa_hamiltonian import build_hamiltonian
except ImportError:                      # run as a flat script (quantum/)
    import sudoku_utils
    from qaoa_hamiltonian import build_hamiltonian

DEFAULT_MAX_CELLS   = 4    # at most 4 cells in the sub-problem
DEFAULT_QUBIT_BUDGET = 20  # cap on total one-hot qubits
DEFAULT_P          = 2     # QAOA depth (p=2 was the reliable choice)
DEFAULT_MAXITER    = 120   # SPSA iterations per restart
DEFAULT_RESTARTS   = 2
DEFAULT_SHOTS      = 1024  # measurements per QAOA step
STEP_QUBIT_BUDGET  = 12    # cap on one-hot qubits per iterative step
DEFAULT_STEP_RETRIES = 3   # QAOA runs per step before the attempt is abandoned
DEFAULT_MAX_ATTEMPTS = 30  # whole-board restarts from the givens
DEFAULT_TIME_BUDGET_S = 100.0  # stop restarting before the 120 s race timeout
DEFAULT_COMMIT     = 'consensus'  # see choose_commit

# ── Live-race effort ─────────────────────────────────────────────────────────
# The game runs QAOA on a classical simulator. Iterative QAOA runs one QAOA
# per sub-problem (~25-55 per board), so the race uses p=1 and 60 SPSA
# iterations per restart. It needs 3 restarts: from a random start, the
# optimizer at p=1 often settles at beta≈pi/2, where the Rx mixer pushes the
# state out of the one-hot subspace and no measured sample is feasible; another
# restart usually finds beta≈0. This is a simulator-effort choice, NOT a
# quantum speedup. The deeper p=2 configuration (DEFAULT_*) is kept for the
# research experiments.
RACE_P        = 1
RACE_MAXITER  = 60
RACE_RESTARTS = 3

# Measured with RACE settings, budget 12, consensus commit, singles-first
# anchoring, on the first 8 of a fixed set of freshly generated Hard puzzles
# (2 runs in parallel): 6/8 full boards correct, mean 23.6 s, max 100.3 s,
# mean 27 steps, mean 7.9 attempts, mean 18.8k circuit evaluations, 12 qubits.
# Budget 14: also 6/8, mean 30.7 s. Budget 16: 5/8, slower (14 ms/eval vs
# ~1 ms at 12 qubits). Strict commit (whole most-frequent feasible sample),
# greedy selection, budget 14: 5/8. Today's single row/col/box selection used
# iteratively: 0/5. A miss is reported as did_not_finish, never as a wrong board.
# SPSA keeps the update loop in NumPy, so no pure-Python optimizer overhead.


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


def select_step_cells(board, qubit_budget=None, skip=(), anchor_groups=True):
    """
    The next iterative-QAOA sub-problem.

    Returns (sub, anchor): `sub` is [(cell, candidates), ...] over empty
    cells using at most `qubit_budget` one-hot qubits ([] when the board has
    no blanks); `anchor` is the index (in `_groups` order) of the row /
    column / box whose blanks were all included, or None.

    1. Anchor: the whole group (every blank of one row, column or box) with
       the fewest qubits that fits the budget and is not in `skip`. With all
       of a group's blanks in one Hamiltonian, every feasible state places
       each missing digit exactly once in that group.
    2. Fill the rest of the budget most-constrained first (fewest
       candidates); among equally constrained cells, the one sharing the
       most rows/columns/boxes with the cells already picked goes first, so
       the Hamiltonian couples them with conflict terms.

    Only candidate counts are used, never a solved value.
    """
    budget = STEP_QUBIT_BUDGET if qubit_budget is None else qubit_budget
    size = len(board)
    pool = [((r, c), sorted(sudoku_utils.candidates(board, r, c)))
            for r in range(size) for c in range(size) if board[r][c] == 0]
    picked, used, anchor = [], 0, None
    if anchor_groups and all(len(cand) > 1 for _, cand in pool):
        options = []
        for index, group in enumerate(_groups(size)):
            members = [entry for entry in pool if entry[0] in group]
            qubits = sum(len(cand) for _, cand in members)
            if members and qubits <= budget and index not in skip:
                options.append((qubits, index, members))
        if options:
            _, anchor, picked = min(options, key=lambda option: option[:2])
            used = sum(len(cand) for _, cand in picked)
            pool = [entry for entry in pool if entry not in picked]
    while pool:
        def key(entry):
            cell, cand = entry
            links = sum(sudoku_utils.shares_group(size, cell, other) for other, _ in picked)
            return (len(cand), -links, cell)
        fitting = [entry for entry in pool if used + len(entry[1]) <= budget]
        if not fitting:
            break
        best = min(fitting, key=key)
        picked.append(best)
        used += len(best[1])
        pool.remove(best)
    if not picked and pool:                   # one cell wider than the budget
        picked.append(min(pool, key=lambda entry: len(entry[1])))
    return picked, anchor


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
# SPSA (Simultaneous Perturbation Stochastic Approximation) replaces COBYLA.
# COBYLA fits a local linear model from one function value per evaluation and
# is slow in pure Python; SPSA is the standard gradient-free optimizer for
# QAOA: it perturbs all 2p angles at once with random ±1 signs and estimates
# the gradient from just two circuit evaluations per iteration. That fixed
# cost per step and tolerance to noisy objectives are why SPSA is used here
# instead of COBYLA. It is implemented with NumPy rather than
# qiskit-algorithms, which is not a project dependency.
SPSA_A = 0.5        # step-size numerator in the decaying schedule
SPSA_C = 0.2        # perturbation-size numerator in the decaying schedule
SPSA_ALPHA = 0.602  # step-size decay exponent (Spall's standard value)
SPSA_GAMMA = 0.101  # perturbation decay exponent (Spall's standard value)

def optimize(cost, n_qubits, initial, p, maxiter, restarts, seed):
    """
    Run SPSA with `restarts` random starts; keep the run whose final
    distribution puts the most probability on feasible states.

    Each iteration perturbs the 2p angles by ±c_k with random signs, estimates
    the gradient from the two objective values, and steps by a_k. Both a_k and
    c_k decay with the standard Spall schedules.

    Returns (probabilities, evaluations, cost_history, params) where params
    is the concatenated [gammas, betas] of the best run.
    """
    feasible = cost <= cost.min() + 1e-6
    # Divide the gradient by the cost span so the step-size constants work on
    # a normalized objective no matter which Hamiltonian is being minimized.
    cost_scale = max(float(cost.max() - cost.min()), 1e-9)
    best = None
    total_evals = 0
    for restart in range(max(1, restarts)):
        rng = np.random.default_rng(None if seed is None else seed + restart)
        x = np.concatenate([
            rng.uniform(0.0, np.pi, p),         # gammas
            rng.uniform(0.0, np.pi / 2, p),     # betas
        ])
        history: list[float] = []

        def objective(params, history=history):
            probs = probabilities(cost, n_qubits, params[:p], params[p:], initial)
            value = float(probs @ cost)
            history.append(value)
            return value

        A = 0.1 * maxiter                       # stabilizes the early steps
        for k in range(1, max(1, maxiter) + 1):
            c_k = SPSA_C / (k ** SPSA_GAMMA)
            a_k = SPSA_A / ((k + A) ** SPSA_ALPHA)
            delta = rng.choice([-1.0, 1.0], size=2 * p)
            f_plus = objective(x + c_k * delta)
            f_minus = objective(x - c_k * delta)
            gradient = (f_plus - f_minus) / (2.0 * c_k * cost_scale) * delta
            x = x - a_k * gradient
        total_evals += len(history)

        probs = probabilities(cost, n_qubits, x[:p], x[p:], initial)
        score = float(probs[feasible].sum())
        if best is None or score > best[0]:
            best = (score, probs, x, history)

    _, probs, params, history = best
    return probs, total_evals, history, params


# ── Measure, decode & commit ──────────────────────────────────────────────────

def _decode(index, offsets, sub):
    """Digits encoded by basis state `index` (one per sub-cell, None if not one-hot)."""
    values = []
    for (start, m), (_, cand) in zip(offsets, sub):
        bits = [bit for bit in range(m) if (int(index) >> (start + bit)) & 1]
        values.append(cand[bits[0]] if len(bits) == 1 else None)
    return values


def _sample(prob, shots, rng):
    """Draw `shots` measurement outcomes; return {state index: count}."""
    normalised = prob / prob.sum()
    draws = rng.choice(len(prob), size=shots, p=normalised)
    values, counts = np.unique(draws, return_counts=True)
    return dict(zip(values.tolist(), counts.tolist()))


def _top_counts(samples, n_qubits, top=15):
    """The `top` most frequent outcomes as {bitstring: count} for the UI."""
    order = sorted(samples.items(), key=lambda item: -item[1])[:top]
    return {format(int(index), f'0{n_qubits}b'): count for index, count in order}


def feasible_samples(samples, cost, offsets, sub):
    """
    The *measured* states with zero violations, decoded, most frequent
    first: [(count, digits), ...]. Only states QAOA actually produced are
    considered; nothing is read off the cost table beyond their own cost.
    """
    feasible = sorted(((count, index) for index, count in samples.items()
                       if cost[index] < 1e-6), key=lambda item: (-item[0], item[1]))
    return [(count, _decode(index, offsets, sub)) for count, index in feasible]


def choose_commit(feasible, commit=DEFAULT_COMMIT, guess=True):
    """
    Which sub-cells to fill from the step's feasible measurements:
    {position in sub: digit}. Every digit is read from a measured sample.

    commit='sample'    : every cell of the most frequent feasible sample.
    commit='consensus' : only the cells whose digit is the same in *every*
                         feasible sample measured. If there is none and
                         `guess` is set, the single cell whose most common
                         digit has the largest share of the feasible shots
                         (its measured marginal), with that digit.
    """
    if not feasible:
        return {}
    top = feasible[0][1]
    if commit == 'sample':
        return dict(enumerate(top))
    agreed = {i: digit for i, digit in enumerate(top)
              if all(values[i] == digit for _, values in feasible)}
    if agreed or not guess:
        return agreed
    shots = sum(count for count, _ in feasible)
    best = None
    for i in range(len(top)):
        tally = {}
        for count, values in feasible:
            tally[values[i]] = tally.get(values[i], 0) + count
        digit, count = max(tally.items(), key=lambda item: (item[1], -item[0]))
        if best is None or count > best[2]:
            best = (i, digit, count)
    return {best[0]: best[1]} if best[2] / shots > 0 else {}


# ── Solve ─────────────────────────────────────────────────────────────────────

def _has_dead_cell(board, size):
    """True if some empty cell has no legal digit left (a committed value was wrong)."""
    return any(not sudoku_utils.candidates(board, r, c)
               for r in range(size) for c in range(size) if board[r][c] == 0)


def _qaoa_step(sub, size, p, maxiter, restarts, shots, rng):
    """
    One QAOA sub-problem: build H_C, optimize the angles, measure `shots`
    times and keep the zero-violation measurements (`feasible_samples`).

    Returns the feasible measurements ([] if none) with the step's metrics.
    """
    cost, offsets, n = build_cost(sub, size)
    initial = init_onehot(offsets, n)
    seed = int(rng.integers(2 ** 31))
    prob, evaluations, history, _ = optimize(cost, n, initial, p, maxiter, restarts, seed)
    samples = _sample(prob, shots, rng)

    c_opt, c_worst = float(cost.min()), float(cost.max())
    expected = float(prob @ cost)
    # Approximation ratio: 1 means the distribution sits on the optimal
    # (zero-cost) sub-assignments; 0 means it is no better than random.
    ratio = 1.0 if c_worst - c_opt < 1e-9 else max(
        0.0, min(1.0, (c_worst - expected) / (c_worst - c_opt)))
    return {
        'feasible': feasible_samples(samples, cost, offsets, sub),
        'evaluations': evaluations,
        'history': history,
        'qubits': n,
        'offsets': offsets,
        'ratio': ratio,
        'expected': expected,
        'optimal': c_opt,
        'feasible_prob': float(prob[cost <= c_opt + 1e-6].sum()),
        'counts': _top_counts(samples, n),
    }


def run(board, box=None, mode='ideal', p=DEFAULT_P, maxiter=DEFAULT_MAXITER,
        restarts=DEFAULT_RESTARTS, shots=DEFAULT_SHOTS,
        qubit_budget=STEP_QUBIT_BUDGET, max_attempts=DEFAULT_MAX_ATTEMPTS,
        step_retries=DEFAULT_STEP_RETRIES, time_budget_s=DEFAULT_TIME_BUDGET_S,
        commit=DEFAULT_COMMIT, anchor_groups=True, seed=None):
    """
    Solve a 9×9 puzzle with iterative QAOA. Every blank gets its digit from a
    QAOA measurement; there is no classical solver.

    Each step picks a small sub-problem (`select_step_cells`), runs QAOA on
    its one-hot cost Hamiltonian, samples `shots` measurements and commits
    the most frequent zero-violation sample. A step with no feasible sample
    is re-run with a new seed, at most `step_retries` runs in total. If a
    commit leaves an empty cell with no candidates (so it was wrong), the
    whole board restarts from the givens with fresh seeds: no undo, no
    backtracking. After `max_attempts` attempts or `time_budget_s` seconds
    the player returns status="did_not_finish", reason="dead end": an
    honest miss, never a wrong board.

    Returns an API-contract SolverResult (docs/api-contract.md) plus the
    flat fields; `_result` documents how per-step metrics are aggregated.
    """
    if mode != 'ideal':
        raise NotImplementedError(
            "noise/mitigation modes are implemented in quantum/experiments (Rayu)")
    size = sudoku_utils.validate_board(board)

    started = perf_counter()
    has_blanks = any(board[r][c] == 0 for r in range(size) for c in range(size))
    if not has_blanks:
        return _result(board, board, 'done', None, 0, 0, 0, {}, None, None, 0.0, [])

    # A given-cell conflict leaves some empty cell with no legal digit; the
    # puzzle is unsolvable, so reject it instead of encoding an empty cell.
    if _has_dead_cell(board, size):
        return _result(None, board, 'did_not_finish', 'unsolvable board',
                       0, 0, 0, {}, None, None, 0.0, [])

    def out_of_time():
        return perf_counter() - started > time_budget_s

    rng = np.random.default_rng(seed)
    total_evals, max_qubits, max_depth, attempts = 0, 0, 0, 0
    depths = {}
    solution, reason = None, 'dead end'
    steps, cells, values = [], [], []          # the latest attempt's record

    while attempts < max(1, max_attempts) and not out_of_time():
        attempts += 1
        work = [row[:] for row in board]
        steps, cells, values = [], [], []
        stale = set()        # anchor groups that committed nothing since the last commit
        failed = False
        while not failed:
            sub, anchor = select_step_cells(work, qubit_budget, skip=stale,
                                            anchor_groups=anchor_groups)
            if not sub:                            # every blank is committed
                break
            for _ in range(max(1, step_retries)):
                step = _qaoa_step(sub, size, p, maxiter, restarts, shots, rng)
                total_evals += step['evaluations']
                # Depth depends only on n and the longest W-state block.
                key = (step['qubits'], max(m for _, m in step['offsets']))
                if key not in depths:
                    depths[key] = build_ansatz(
                        step['qubits'], np.zeros(1 << step['qubits']),
                        np.zeros(p), np.zeros(p), step['offsets']).depth()
                max_qubits = max(max_qubits, step['qubits'])
                max_depth = max(max_depth, depths[key])
                if step['feasible'] or out_of_time():
                    break
            steps.append(step)
            if not step['feasible']:               # no measured state was valid
                failed = True
                break
            # Guess only once every fitting anchor group has been tried.
            chosen = choose_commit(step['feasible'], commit, guess=anchor is None)
            if not chosen:
                stale.add(anchor)
                continue
            stale.clear()
            for position, value in sorted(chosen.items()):
                cell = sub[position][0]
                work[cell[0]][cell[1]] = value
                cells.append(list(cell))
                values.append(value)
            failed = _has_dead_cell(work, size) or out_of_time()
        if not failed and sudoku_utils.is_valid_solution(work):
            solution, reason = work, None
            break

    def mean(key):
        return float(np.mean([step[key] for step in steps])) if steps else None

    return _result(
        solution, board, 'done' if solution is not None else 'did_not_finish', reason,
        total_evals, max_qubits, max_depth, steps[-1]['counts'] if steps else {},
        [value for step in steps for value in step['history']], mean('ratio'),
        (perf_counter() - started) * 1000.0, cells,
        values=values, expected_cost=mean('expected'), optimal_cost=mean('optimal'),
        feasible_prob=mean('feasible_prob'), shots=shots,
        steps=len(steps), attempts=attempts,
    )


def _result(solution, givens, status, reason, evaluations, qubits, depth,
            counts, history, ratio, time_ms, sub_cells, values=None,
            expected_cost=None, optimal_cost=None, feasible_prob=None, shots=0,
            steps=0, attempts=0):
    """
    Assemble the SolverResult shape from docs/api-contract.md.

    Aggregation over the iterative run: `evaluations` counts every circuit
    evaluation of every step, retry and attempt; `qubits` / `depth` are the
    largest of any step; `ratio`, `expected_cost`, `optimal_cost` and
    `feasible_prob` are means over the final attempt's steps; `history` is
    the final attempt's per-step cost histories concatenated in order;
    `counts` is the final step's measurement histogram; `sub_cells` /
    `sub_values` are every cell QAOA committed in the final attempt, in
    commit order (all blanks on success); `steps` is the number of QAOA
    sub-problems in the final attempt and `attempts` the number of board
    attempts (1 + restarts).
    """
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
        'steps': steps,
        'attempts': attempts,
    }


# ── Quick test ────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from backend.puzzle_generator import generate_puzzle

    puzzle = generate_puzzle('hard')['givens']

    print("Iterative QAOA on a generated Hard puzzle...")
    result = run(puzzle, seed=1)
    print(f"  status={result['status']}  correct={result['correct']}")
    print(f"  steps={result['steps']}  attempts={result['attempts']}  "
          f"cells committed={len(result['sub_cells'])}")
    print(f"  qubits={result['qubits']}  depth={result['circuit_depth']}  "
          f"evaluations={result['circuit_evaluations']}")
    print(f"  <C>={result['expected_cost']:.2f}  optimal={result['optimal_cost']:.2f}  "
          f"approx_ratio={result['approximation_ratio']:.3f}  "
          f"feasible={result['feasible_probability']:.2f}")
    print(f"  time={result['time_ms']:.0f}ms")
