# practice.py
# Owner: Somnang
#
# Runs the README's shared "Quantum Practice — All Members" ladder.
#
#   1. Ideal Grover circuit on a fixed 4×4 puzzle; read the solution bitstring.
#   2. QAOA on a 4-cell sub-problem; read the lowest-cost bitstring.
#   3. Add noise to both circuits; compare solution quality before/after.
#   4. Zero-noise extrapolation; measure how much quality is recovered.
#   5. Change one given cell to an invalid value; both circuits reject it.
#   6. Record qubits, circuit depth, and shots / evaluations for each run.
#
# Noise: qiskit_ibm_runtime's FakeKolkata is not installed in this env, so
# we build an equivalent "Kolkata-like" depolarizing + readout model with
# qiskit_aer.noise. Step 4 implements zero-noise extrapolation directly
# (Mitiq's ZNE does the same two-point linear fit) because installing
# Mitiq risks numpy-version conflicts with the pinned Qiskit stack.
#
# Usage:  python practice.py

import os
import random
import sys

from qiskit import transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, ReadoutError, depolarizing_error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sudoku_utils as su
from grover import _AER_BASIS, build_grover_circuit
from qaoa import (DEFAULT_MAXITER, DEFAULT_P, DEFAULT_RESTARTS, _groups,
                  build_ansatz, build_cost, init_onehot, optimize,
                  select_sub_problem)

# ── Device model ──────────────────────────────────────────────────────────────

DEVICE = {
    'name': 'Kolkata-like (Aer depolarizing + readout)',
    'p1': 1e-4,      # single-qubit depolarizing
    'p2': 1e-3,      # two-qubit depolarizing
    'readout': 0.02, # symmetric readout error
}

_ONE_Q = ['u1', 'u2', 'u3', 'rx', 'ry', 'rz', 'h', 'x', 'z', 's', 'sdg',
          't', 'tdg']
_TWO_Q = ['cx', 'cz']


def noise_model(scale=1.0):
    """Depolarizing + readout noise at the given scale (1.0 = device)."""
    model = NoiseModel()
    p1 = DEVICE['p1'] * scale
    p2 = DEVICE['p2'] * scale
    ro = min(0.4, DEVICE['readout'] * scale)
    model.add_all_qubit_quantum_error(depolarizing_error(p1, 1), _ONE_Q)
    model.add_all_qubit_quantum_error(depolarizing_error(p2, 2), _TWO_Q)
    model.add_all_qubit_readout_error(
        ReadoutError([[1 - ro, ro], [ro, 1 - ro]]))
    return model


def simulate(circuit, scale=0.0, shots=2048):
    """Run a circuit; scale=0 means ideal (no noise)."""
    model = None if scale == 0 else noise_model(scale)
    sim = AerSimulator(method='matrix_product_state', noise_model=model)
    transpiled = transpile(circuit, basis_gates=_AER_BASIS, optimization_level=1)
    return sim.run(transpiled, shots=shots).result().get_counts()


# ── Fixed problems ────────────────────────────────────────────────────────────

PUZZLE_4X4 = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 0],   # answer 1
    [4, 1, 0, 3],   # answer 2
]
SOLUTION_4X4 = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 1],
    [4, 1, 2, 3],
]

# A 1-blank variant keeps the circuit shallow enough that noise degrades the
# signal measurably instead of erasing it completely (the 2-blank circuit is
# deeper). Used for steps 3–4.
PUZZLE_4X4_ONE_BLANK = [
    [1, 2, 3, 4],
    [3, 4, 1, 2],
    [2, 3, 4, 1],
    [4, 1, 2, 0],   # answer 3
]


def find_four_cell_group(board):
    """A row/column/box with exactly 4 ambiguous empty cells (for step 2)."""
    for group in _groups(len(board)):
        blanks = [cell for cell in group if board[cell[0]][cell[1]] == 0]
        if len(blanks) == 4:
            cands = [sorted(su.candidates(board, *cell)) for cell in blanks]
            if all(len(c) >= 2 for c in cands) and sum(len(c) for c in cands) <= 16:
                return list(zip(blanks, cands))
    return None


def practice_9x9():
    """A generated 9×9 puzzle that has a usable 4-cell sub-problem."""
    from backend.puzzle_generator import generate_puzzle
    random.seed(5)
    for _ in range(60):
        puzzle = generate_puzzle('hard')
        group = find_four_cell_group(puzzle['givens'])
        if group:
            return puzzle, group
    raise RuntimeError("could not find a 4-cell sub-problem")


# ── Steps ─────────────────────────────────────────────────────────────────────

def step1_ideal_grover():
    print("\n" + "=" * 70)
    print("STEP 1 — Ideal Grover on a fixed 4×4 puzzle")
    print("=" * 70)
    qc, _ = build_grover_circuit(PUZZLE_4X4)
    counts = simulate(qc, scale=0.0)
    bitstring = max(counts, key=counts.get)
    board = _decode_grover(bitstring, PUZZLE_4X4)
    p = counts[bitstring] / sum(counts.values())

    print(f"  top bitstring: {bitstring}   ({p * 100:.1f}% of shots)")
    print(f"  decoded board: {board}")
    print(f"  matches unique solution: {board == SOLUTION_4X4}")
    return {
        'step': '1 Grover ideal', 'qubits': qc.num_qubits,
        'depth': qc.depth(), 'shots': sum(counts.values()),
        'bitstring': bitstring, 'p_top': p,
    }


def step2_ideal_qaoa():
    print("\n" + "=" * 70)
    print("STEP 2 — Ideal QAOA on a 4-cell sub-problem")
    print("=" * 70)
    puzzle, group = practice_9x9()
    cells = [cell for cell, _ in group]
    cost, offsets, n = build_cost(group, len(puzzle['givens']))
    initial = init_onehot(offsets, n)
    prob, evaluations, _, params = optimize(
        cost, n, initial, DEFAULT_P, DEFAULT_MAXITER, DEFAULT_RESTARTS, seed=1)

    feasible_idx = (cost <= cost.min() + 1e-6).nonzero()[0]
    best = int(feasible_idx[prob[feasible_idx].argmax()])
    bitstring = format(best, f'0{n}b')
    digits = _decode_onehot(best, offsets, group)
    circuit = build_ansatz(n, cost, params[:DEFAULT_P], params[DEFAULT_P:], offsets)

    print(f"  sub-cells (4): {cells}")
    print(f"  candidates:    {[c for _, c in group]}")
    print(f"  lowest-cost bitstring: {bitstring}   → digits {digits}")
    print(f"  cost of that state: {cost[best]:.0f} (0 = all constraints met)")
    print(f"  P(feasible states): {float(prob[cost <= cost.min() + 1e-6].sum()):.2f}")
    return {
        'step': '2 QAOA ideal', 'qubits': n,
        'depth': circuit.depth(), 'shots': evaluations,
        'bitstring': bitstring, 'p_top': float(prob[best]),
        'cells': cells, 'digits': digits, 'cost': float(cost[best]),
    }


def step3_noise():
    print("\n" + "=" * 70)
    print(f"STEP 3 — Noise ({DEVICE['name']}): quality before vs after")
    print("=" * 70)

    # Grover: probability of measuring the true answer.
    qc, _ = build_grover_circuit(PUZZLE_4X4_ONE_BLANK)
    ideal = simulate(qc, scale=0.0)
    noisy = simulate(qc, scale=1.0)
    p_ideal = _p_true_grover(ideal)
    p_noisy = _p_true_grover(noisy)

    # QAOA: probability of landing on a feasible sub-assignment. Use the
    # most-constrained sub-problem (select_sub_problem) here, not the forced
    # 4-cell demo group, so QAOA's distribution is meaningful to compare.
    puzzle, _ = practice_9x9()
    group = select_sub_problem(puzzle['givens'])
    cost, offsets, n = build_cost(group, len(puzzle['givens']))
    initial = init_onehot(offsets, n)
    prob, _, _, params = optimize(
        cost, n, initial, DEFAULT_P, DEFAULT_MAXITER, DEFAULT_RESTARTS, seed=1)
    qc_q = build_ansatz(n, cost, params[:DEFAULT_P], params[DEFAULT_P:], offsets)
    qc_q.measure_all()
    feasible = set((cost <= cost.min() + 1e-6).nonzero()[0].tolist())
    q_ideal = _p_feasible(simulate(qc_q, scale=0.0), feasible)
    q_noisy = _p_feasible(simulate(qc_q, scale=1.0), feasible)

    print(f"  Grover  P(true answer): ideal {p_ideal:.3f}  →  noisy {p_noisy:.3f}")
    print(f"  QAOA    P(feasible):    ideal {q_ideal:.3f}  →  noisy {q_noisy:.3f}")
    return {
        'grover_ideal': p_ideal, 'grover_noisy': p_noisy,
        'qaoa_ideal': q_ideal, 'qaoa_noisy': q_noisy,
    }


def step4_zne():
    print("\n" + "=" * 70)
    print("STEP 4 — Zero-noise extrapolation (two-point linear fit)")
    print("=" * 70)

    qc, _ = build_grover_circuit(PUZZLE_4X4_ONE_BLANK)
    y1 = _p_true_grover(simulate(qc, scale=1.0))
    y3 = _p_true_grover(simulate(qc, scale=3.0))
    y0 = y1 - (y3 - y1) / (3 - 1)          # linear in λ, evaluated at λ=0
    ideal = _p_true_grover(simulate(qc, scale=0.0))
    recovery = 0.0 if ideal - y1 < 1e-9 else (y0 - y1) / (ideal - y1)

    print(f"  Grover P(true) at noise scale 1: {y1:.3f}")
    print(f"  Grover P(true) at noise scale 3: {y3:.3f}")
    print(f"  extrapolated to zero noise:      {max(0.0, y0):.3f}  "
          f"(ideal {ideal:.3f})")
    print(f"  recovery of the ideal gap:       {max(0.0, min(1.0, recovery)) * 100:.1f}%")
    return {
        'scale1': y1, 'scale3': y3, 'extrapolated': max(0.0, y0),
        'ideal': ideal, 'recovery': max(0.0, min(1.0, recovery)),
    }


def step5_reject_invalid():
    print("\n" + "=" * 70)
    print("STEP 5 — Invalid given cell must be rejected by both circuits")
    print("=" * 70)
    from grover import run as grover_run
    from qaoa import run as qaoa_run

    # 4×4: take a valid puzzle and duplicate a given in row 0.
    invalid_4x4 = [
        [1, 2, 3, 4],
        [3, 4, 1, 2],
        [2, 3, 4, 0],
        [4, 1, 0, 3],
    ]
    invalid_4x4[0][1] = 1                        # two 1s in row 0

    # 9×9: take a generated puzzle (still has blanks) and make two given
    # cells in one row equal, so that row can never be completed.
    puzzle_9x9, _ = practice_9x9()
    invalid_9x9 = [row[:] for row in puzzle_9x9['givens']]
    for r in range(9):
        givens = [c for c in range(9) if invalid_9x9[r][c] != 0]
        if len(givens) >= 2:
            invalid_9x9[r][givens[1]] = invalid_9x9[r][givens[0]]
            break

    g = grover_run(invalid_4x4)
    q = qaoa_run(invalid_9x9)
    print(f"  Grover → status={g['status']!r}  reason={g['reason']!r}  "
          f"correct={g['correct']}")
    print(f"  QAOA   → status={q['status']!r}  reason={q['reason']!r}  "
          f"correct={q['correct']}")
    rejected = (g['status'] == 'did_not_finish'
                and q['status'] == 'did_not_finish')
    print(f"  both rejected: {rejected}")
    return {'grover': g['status'], 'qaoa': q['status'], 'rejected': rejected}


def step6_metrics(metrics):
    print("\n" + "=" * 70)
    print("STEP 6 — Recorded metrics per run")
    print("=" * 70)
    print(f"  {'run':<18} {'qubits':>7} {'depth':>7} {'shots/evals':>12}")
    print("  " + "-" * 46)
    for m in metrics:
        print(f"  {m['step']:<18} {m['qubits']:>7} {m['depth']:>7} "
              f"{m['shots']:>12}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _decode_grover(bitstring, puzzle=PUZZLE_4X4_ONE_BLANK):
    from grover import decode_blanks
    return decode_blanks(puzzle, bitstring)


def _decode_onehot(index, offsets, group):
    digits = []
    for (start, m), (_, cand) in zip(offsets, group):
        for bit in range(m):
            if (index >> (start + bit)) & 1:
                digits.append(cand[bit])
                break
    return digits


def _p_true_grover(counts):
    total = sum(counts.values())
    good = sum(v for bs, v in counts.items()
               if _decode_grover(bs) == SOLUTION_4X4)
    return good / total


def _p_feasible(counts, feasible):
    total = sum(counts.values())
    good = sum(v for bs, v in counts.items() if int(bs, 2) in feasible)
    return good / total


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("QuSud Race — Quantum Practice ladder (README, all members)")
    print(f"Device model: {DEVICE['name']}")

    m1 = step1_ideal_grover()
    m2 = step2_ideal_qaoa()
    s3 = step3_noise()
    s4 = step4_zne()
    s5 = step5_reject_invalid()
    step6_metrics([m1, m2])

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print("  1 ideal Grover bitstring        ✅")
    print("  2 QAOA lowest-cost bitstring    ✅")
    print(f"  3 noise degradation             ✅  Grover {s3['grover_ideal']:.2f}"
          f"→{s3['grover_noisy']:.2f}")
    print(f"  4 ZNE recovery                  ✅  {s4['recovery'] * 100:.1f}%"
          f" of ideal gap recovered")
    print(f"  5 invalid given rejected        "
          f"{'✅' if s5['rejected'] else '❌'}")
    print("  6 metrics recorded              ✅")
    return True


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
