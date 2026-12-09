# grover.py
# Owner: Somnang — Quantum Algorithm Engineer
#
# Grover's Search for 4x4 Sudoku (Easy level) over the WHOLE board.
#
# Strategy:
#   1. Allocate 2 data qubits per EMPTY cell (digit d <-> binary d-1, the
#      encoder's VALUE_TO_BITS). Given cells get no qubits: they only appear
#      inside the oracle, as classical constants.
#   2. Put every data qubit in superposition: all 4^k assignments of the k
#      blanks at once. No classical solver, no candidate pruning.
#   3. Run floor(pi/4 * sqrt(4^k)) Grover iterations (oracle + diffusion);
#      the puzzle has a unique solution, so M = 1.
#   4. Measure. The most frequent bitstring is decoded into the blanks and
#      merged into the givens; only that one measured board is checked.
#
# Oracle (Microsoft's Q# Sudoku sample uses the same split):
#   - blank vs given: for every digit a blank can't be (a given in its row,
#     column or box) an X-conjugated Toffoli compares the blank's 2 qubits
#     with that constant. A blank's checks are mutually exclusive (it holds
#     one digit), so they all XOR into ONE flag qubit per blank.
#   - blank vs blank: add_neq_check (XNOR + Toffoli, computed in place on
#     the second blank's qubits) sets one flag per pair of blanks that share
#     a row, column or box.
#   The phase qubit (|->) flips iff every flag is 0, then all flags are
#   uncomputed back to |0>.
#
# Qubit layout: 2k data + (blank flags) + (blank-pair flags)
# + 1 phase. Simulated gate by gate on Aer: statevector when the circuit
# is narrow enough, else matrix_product_state.

import math
from time import perf_counter

from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister, transpile
from qiskit_aer import AerSimulator

try:                                     # imported as a package (backend)
    from .circuit_artifacts import save_circuit_png
    from .encoder import VALUE_TO_BITS, BITS_TO_VALUE, cell_qubits, decode_bitstring
    from . import sudoku_utils
except ImportError:                      # run as a flat script (quantum/)
    from circuit_artifacts import save_circuit_png
    from encoder import VALUE_TO_BITS, BITS_TO_VALUE, cell_qubits, decode_bitstring
    import sudoku_utils

SIZE = 4

# Basis that Aer's MPS method accepts (decomposes mcx to cx/ccx).
# Transpiling without a backend avoids the 63-qubit coupling-map cap.
_AER_BASIS = ['x', 'h', 'z', 'cx', 'cz', 'ccx', 'rz', 'ry', 'rx', 'u',
              'tdg', 'sdg', 't', 's']

# Widest circuit simulated as a dense statevector; wider ones use MPS.
STATEVECTOR_MAX_QUBITS = 28


# ── Board layout ──────────────────────────────────────────────────────────────

def blank_cells(board):
    """Empty cells in reading order; blank i owns data qubits 2i (low), 2i+1 (high)."""
    return [(r, c) for r in range(SIZE) for c in range(SIZE) if board[r][c] == 0]


def forbidden_digits(board, cell):
    """
    Given digits in `cell`'s row, column or box: the "(empty square, digit it
    can't be)" constants the oracle compares the blank against.
    """
    return sorted({board[r][c] for r in range(SIZE) for c in range(SIZE)
                   if board[r][c] != 0 and (r, c) != cell and sudoku_utils.shares_group(SIZE, cell, (r, c))})


def active_constraint_pairs(empty_cells):
    """
    Pairs (i, j), i < j, of indices into `empty_cells` whose cells share a
    row, column or box. Only these blank-vs-blank pairs need a quantum
    equality check; constraints against givens are checked as constants,
    and given-vs-given pairs never change.
    """
    return [(i, j)
            for i in range(len(empty_cells))
            for j in range(i + 1, len(empty_cells))
            if sudoku_utils.shares_group(SIZE, empty_cells[i], empty_cells[j])]


def oracle_layout(board):
    """
    How build_oracle uses its ancilla register for `board`:

        blanks       — empty cells (reading order)
        forbidden    — {blank index: given digits it can't be}; a blank with
                       no forbidden digit gets no flag
        pairs        — blank-vs-blank index pairs (active_constraint_pairs)
        num_ancillas — one flag per constrained blank + one per pair

    Ancilla order: [blank flags..., pair flags...]. No scratch qubits: the
    blank-vs-blank check runs in place (add_neq_check).
    """
    blanks = blank_cells(board)
    forbidden = {i: forbidden_digits(board, cell) for i, cell in enumerate(blanks)}
    forbidden = {i: digits for i, digits in forbidden.items() if digits}
    pairs = active_constraint_pairs(blanks)
    return {
        'blanks': blanks,
        'forbidden': forbidden,
        'pairs': pairs,
        'num_ancillas': len(forbidden) + len(pairs),
    }


# ── Constraint checks ─────────────────────────────────────────────────────────

def add_neq_check(qc, cell_a, cell_b, anc):
    """
    Flip anc[-1] if cell_a == cell_b (constraint VIOLATION).

    XNOR + Toffoli, computed IN PLACE on cell_b to save two scratch qubits:
    CX folds cell_a into cell_b (cell_b becomes a XOR b, bit by bit), X
    turns that into XNOR (1 = bits equal), the Toffoli fires iff both bits
    are equal, then everything is undone so cell_b is restored exactly.
    Only anc[-1] is touched; any other entries of `anc` are ignored (they
    were the old scratch bits).

    cell_a = (low_qubit, high_qubit)
    cell_b = (low_qubit, high_qubit)
    anc    = [..., result]
    """
    la, ha = cell_a
    lb, hb = cell_b
    res = anc[-1]

    qc.cx(la, lb)          # lb = XNOR(la, lb) after the X below
    qc.cx(ha, hb)          # hb = XNOR(ha, hb) after the X below
    qc.x([lb, hb])
    qc.ccx(lb, hb, res)    # res ^= (cell_a == cell_b)
    qc.x([lb, hb])         # uncompute: restore cell_b
    qc.cx(ha, hb)
    qc.cx(la, lb)


def add_given_check(qc, cell, digit, flag):
    """
    Flip `flag` if the blank's qubits `cell` = (low, high) hold the classical
    constant `digit`: a Toffoli whose controls are X-conjugated where the
    constant's bit is 0.
    """
    low, high = cell
    low_bit, high_bit = VALUE_TO_BITS[digit]
    zeros = [q for q, bit in ((low, low_bit), (high, high_bit)) if bit == 0]
    if zeros:
        qc.x(zeros)
    qc.ccx(low, high, flag)
    if zeros:
        qc.x(zeros)


# ── Oracle ────────────────────────────────────────────────────────────────────

def _apply_checks(qc, layout, data_qubits, ancilla_qubits, reverse=False):
    """Set every flag to 1 iff its constraint is violated. Self-inverse."""
    flags = list(ancilla_qubits[:layout['num_ancillas']])
    blank_flags = flags[:len(layout['forbidden'])]
    pair_flags = flags[len(layout['forbidden']):]

    def cell(i):
        return data_qubits[2 * i], data_qubits[2 * i + 1]

    checks = [(add_given_check, (cell(i), value, flag))
              for flag, (i, values) in zip(blank_flags, layout['forbidden'].items())
              for value in values]
    checks += [(add_neq_check, (cell(i), cell(j), [flag]))
               for flag, (i, j) in zip(pair_flags, layout['pairs'])]

    for check, args in (reversed(checks) if reverse else checks):
        check(qc, *args)
    return flags


def build_oracle(qc, board, data_qubits, ancilla_qubits, phase_qubit):
    """
    Phase-kickback oracle for a 4x4 Sudoku board: flips the phase of every
    assignment of the blanks that obeys all row, column and box rules.

    `data_qubits`    — 2 per blank, blank i at [2i] (low) and [2i+1] (high)
    `ancilla_qubits` — at least oracle_layout(board)['num_ancillas'], all |0>
    `phase_qubit`    — prepared in |->

    Givens never get qubits: each "blank can't be digit d" rule is a
    comparison against the constant d (add_given_check). All of one blank's
    given checks XOR into one flag because at most one of them can fire.
    Blank-vs-blank pairs use add_neq_check. The phase flips iff every flag
    is 0; then the flags are uncomputed, so every ancilla returns to |0>
    and the oracle is a pure phase on the data register.
    """
    layout = oracle_layout(board)
    flags = _apply_checks(qc, layout, data_qubits, ancilla_qubits)

    if flags:
        qc.x(flags)                        # 1 = constraint satisfied
        qc.mcx(flags, phase_qubit)         # all satisfied → kickback −1
        qc.x(flags)
    else:                                  # nothing can be violated: all valid
        qc.x(phase_qubit)

    _apply_checks(qc, layout, data_qubits, ancilla_qubits, reverse=True)


# ── Diffusion Operator ────────────────────────────────────────────────────────

def build_diffusion(qc, empty_qubits):
    """
    Grover diffusion (inversion about the mean) over the empty cell qubits.
    """
    n = len(empty_qubits)

    qc.h(empty_qubits)
    qc.x(empty_qubits)

    if n == 1:
        qc.z(empty_qubits[0])
    elif n == 2:
        qc.cz(empty_qubits[0], empty_qubits[1])
    else:
        target   = empty_qubits[-1]
        controls = empty_qubits[:-1]
        qc.h(target)
        qc.mcx(controls, target)
        qc.h(target)

    qc.x(empty_qubits)
    qc.h(empty_qubits)


# ── Full Circuit ──────────────────────────────────────────────────────────────

def grover_iterations(num_blanks):
    """
    floor(pi/4 * sqrt(4^k)), at least 1 (one marked board, M = 1).
    Floor, not round: rounding up overshoots for small N (N=4 wants 1
    iteration, but round(1.57) = 2 rotates past the marked state).
    """
    return max(1, math.floor((math.pi / 4) * math.sqrt(4 ** num_blanks)))


def build_grover_circuit(board, num_iterations=None):
    """
    Build the full-board Grover circuit for a 4x4 Sudoku board.

    Registers: data (2 per blank), anc (oracle_layout), phase (1), and a
    classical `meas` register over the data qubits only. Measured bitstrings
    are Qiskit little-endian (rightmost char = low bit of the first blank in
    reading order); decode them with decode_blanks(board, bitstring).

    Returns:
        qc            — the QuantumCircuit
        empty_qubits  — the data qubits (the search space)
    """
    layout = oracle_layout(board)
    num_blanks = len(layout['blanks'])
    if num_blanks == 0:
        raise ValueError("board has no empty cells to search")
    if num_iterations is None:
        num_iterations = grover_iterations(num_blanks)

    data  = QuantumRegister(2 * num_blanks,         'data')
    anc   = QuantumRegister(layout['num_ancillas'], 'anc')
    phase = QuantumRegister(1,                      'phase')
    meas  = ClassicalRegister(2 * num_blanks,       'meas')
    qc = QuantumCircuit(data, anc, phase, meas)

    empty_qubits = list(data)
    qc.h(empty_qubits)                     # all 4^k assignments

    qc.x(phase[0])                         # phase qubit → |->
    qc.h(phase[0])

    for _ in range(num_iterations):
        build_oracle(qc, board, empty_qubits, anc, phase[0])
        build_diffusion(qc, empty_qubits)

    qc.measure(data, meas)
    return qc, empty_qubits


# ── Measurement decoding ──────────────────────────────────────────────────────

def decode_blanks(board, bitstring):
    """
    Merge a measured data-register bitstring into the givens. Qiskit order:
    counted from the right, bits 2i / 2i+1 are blank i's low / high bit.
    """
    bits = bitstring.replace(' ', '')[::-1]
    solved = [row[:] for row in board]
    for i, (r, c) in enumerate(blank_cells(board)):
        solved[r][c] = BITS_TO_VALUE[(int(bits[2 * i]), int(bits[2 * i + 1]))]
    return solved


def board_bitstring(board):
    """
    A complete 4x4 board as the encoder's 32-bit Qiskit bitstring (cell
    (r,c) at qubits cell_qubits(r,c), qubit 0 rightmost): the inverse of
    encoder.decode_bitstring.
    """
    bits = ['0'] * (2 * SIZE * SIZE)
    for r in range(SIZE):
        for c in range(SIZE):
            low_q, high_q = cell_qubits(r, c)
            low_bit, high_bit = VALUE_TO_BITS[board[r][c]]
            bits[low_q], bits[high_q] = str(low_bit), str(high_bit)
    return ''.join(reversed(bits))


def board_counts(board, counts):
    """Data-register counts → counts keyed by the full 32-bit board bitstring."""
    full = {}
    for bits, shots in counts.items():
        key = board_bitstring(decode_blanks(board, bits))
        full[key] = full.get(key, 0) + shots
    return full


# ── Run ───────────────────────────────────────────────────────────────────────

def simulate(qc, shots=2048, seed=None):
    """Gate-by-gate Aer run: statevector if narrow enough, else MPS."""
    if qc.num_qubits <= STATEVECTOR_MAX_QUBITS:
        sim = AerSimulator(method='statevector')
        compiled = transpile(qc, sim, optimization_level=1)
    else:
        sim = AerSimulator(method='matrix_product_state')
        compiled = transpile(qc, basis_gates=_AER_BASIS, optimization_level=1)
    return sim.run(compiled, shots=shots, seed_simulator=seed).result().get_counts()


def run(board, box=None, mode='ideal', shots=2048, seed=None):
    """
    Solve a 4x4 puzzle with full-board Grover search and return an
    API-contract SolverResult (see docs/api-contract.md).

    Every empty cell is searched (N = 4^k for k blanks); nothing is solved
    classically. The answer is the most frequent measured board, accepted
    only if that one board is a valid, complete Sudoku.

    `measurement_counts` keys are full-board 32-bit bitstrings in the
    encoder's layout (decode with encoder.decode_bitstring). The givens are
    constants, so keys differ only in the searched cells (`searched_cells`,
    every blank in reading order).
    """
    if mode != 'ideal':
        raise NotImplementedError(
            "noise modes are implemented in quantum/experiments (Rayu)")
    sudoku_utils.validate_board(board)
    if len(board) != SIZE:
        raise ValueError("Grover solver only supports the 4x4 Easy level")

    started = perf_counter()
    blanks = blank_cells(board)

    if not blanks:
        elapsed_ms = (perf_counter() - started) * 1000.0
        if sudoku_utils.is_valid_solution(board):
            return _result(board, board, 0, 0, 0, {}, shots, elapsed_ms, [])
        return _result(None, board, 0, 0, 0, {}, shots, elapsed_ms, [],
                       status='did_not_finish', reason='unsolvable board')

    qc, _ = build_grover_circuit(board)
    counts = board_counts(board, simulate(qc, shots=shots, seed=seed))
    measured = decode_bitstring(max(sorted(counts), key=counts.get))

    layout = oracle_layout(board)
    iterations = grover_iterations(len(blanks))
    checks = iterations * (sum(len(v) for v in layout['forbidden'].values())
                           + len(layout['pairs']))
    searched = [list(cell) for cell in blanks]
    elapsed_ms = (perf_counter() - started) * 1000.0

    if not sudoku_utils.is_valid_solution(measured):
        # Conflicting givens (no board can be marked) or an unlucky shot.
        return _result(None, board, iterations, checks, qc.num_qubits, counts,
                       shots, elapsed_ms, searched, qc.depth(),
                       status='did_not_finish', reason='no valid board measured')
    save_circuit_png(qc, board, "grover")
    return _result(measured, board, iterations, checks, qc.num_qubits, counts,
                   shots, elapsed_ms, searched, qc.depth())


def _result(solution, givens, oracle_calls, constraint_checks, qubits,
            counts, shots, time_ms, searched_cells, depth=0,
            status='done', reason=None):
    """Assemble the SolverResult shape from docs/api-contract.md."""
    correct = (solution is not None
               and sudoku_utils.is_valid_solution(solution)
               and sudoku_utils.consistent_with_givens(solution, givens))
    return {
        'player': 'quantum',
        'algorithm': 'grover',
        'status': status,
        'reason': reason,
        'solution': solution,
        'correct': correct,
        'time_ms': time_ms,
        'search_cost': {'metric': 'oracle_calls', 'value': oracle_calls},
        'quantum': {
            'mode': 'ideal',
            'qubits': qubits,
            'circuit_depth': depth,
            'shots': shots,
            'measurement_counts': counts,
            'cost_history': None,
            'approximation_ratio': None,
            'searched_cells': searched_cells,
        },
        # Somnang's flat fields (README return spec)
        'oracle_calls': oracle_calls,
        'constraint_checks': constraint_checks,
        'qubits': qubits,
        'circuit_depth': depth,
        'shots': shots,
        'searched_cells': searched_cells,
        'measurement_counts': counts,
    }


# ── Validation ────────────────────────────────────────────────────────────────

is_valid_solution = sudoku_utils.is_valid_solution


# ── Quick test ────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    test_board = [
        [1, 2, 3, 4],
        [3, 4, 1, 2],
        [2, 3, 4, 0],   # answer = 1
        [4, 1, 0, 3],   # answer = 2
    ]

    print("Running full-board Grover's Search on 4x4 Sudoku (2 empty cells)...")
    for row in test_board:
        print(" ", row)

    result = run(test_board, shots=2048)

    print(f"\nQubits:        {result['qubits']}")
    print(f"Circuit depth: {result['circuit_depth']}")
    print(f"Oracle calls:  {result['oracle_calls']}")
    print(f"Status:        {result['status']}  correct={result['correct']}")
    print("Solution:")
    for row in result['solution'] or []:
        print(" ", row)

    print("\nTop 5 outcomes:")
    top5 = sorted(result['measurement_counts'].items(), key=lambda x: x[1], reverse=True)[:5]
    total = sum(result['measurement_counts'].values())
    for bs, cnt in top5:
        dec = decode_bitstring(bs)
        print(f"  {cnt:4d} shots ({cnt/total*100:5.1f}%)  "
              f"cell(2,3)={dec[2][3]}  cell(3,2)={dec[3][2]}  "
              f"valid={is_valid_solution(dec)}")
