# show_circuits.py
# Renders the two solver circuits as images for a presentation.
#
#   python show_circuits.py            # write docs/figures/*.png + *.svg
#   python show_circuits.py --noise    # also print the FakeKolkata noise numbers
#
# Grover is drawn with the oracle and diffusion as single labelled blocks:
# flattened it is 50 qubits and depth >1000, which is unreadable on one page.
# QAOA is drawn exactly as build_ansatz produces it.

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Gate

from encoder import cell_qubits, encode_board
from grover import (TOTAL_QUBITS, active_constraint_pairs, build_diffusion,
                    build_oracle)
from qaoa import _append_onehot_preparation, build_cost, select_sub_problem

FIGURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "figures")
GROVER_BOARD = [[1, 2, 3, 4], [3, 4, 1, 2], [2, 3, 4, 0], [4, 1, 0, 3]]


def grover_display_circuit(board=GROVER_BOARD):
    """The Easy circuit with one Grover iteration shown as two labelled blocks."""
    givens, empty_cells = encode_board(board)
    empty_idx = [q for cell in empty_cells for q in cell_qubits(*cell)]
    n_anc = 3 + len(active_constraint_pairs(empty_cells)) + 1

    data = QuantumRegister(TOTAL_QUBITS, "data")
    anc = QuantumRegister(n_anc, "anc")
    phase = QuantumRegister(1, "phase")
    qc = QuantumCircuit(data, anc, phase)

    for qubit, value in givens:
        if value == 1:
            qc.x(data[qubit])
    qc.h([data[q] for q in empty_idx])
    qc.x(phase[0])
    qc.h(phase[0])

    oracle = QuantumCircuit(data, anc, phase)
    build_oracle(oracle, data, anc, phase[0], empty_cells)
    diffusion = QuantumCircuit(QuantumRegister(len(empty_idx), "d"))
    build_diffusion(diffusion, diffusion.qubits)

    qc.append(oracle.to_gate(label="Oracle"), qc.qubits[:oracle.num_qubits])
    qc.append(diffusion.to_gate(label="Diffusion"), [data[q] for q in empty_idx])
    return qc, len(empty_cells)


def qaoa_display_circuit():
    """The Hard ansatz on one generated sub-problem (p = 2 layers)."""
    from backend.puzzle_generator import generate_puzzle

    puzzle = generate_puzzle("hard")["givens"]
    sub = select_sub_problem(puzzle)
    cost, offsets, n = build_cost(sub, 9)
    gammas, betas = [0.6, 0.4], [0.3, 0.2]

    # Same gates as build_ansatz, but the phase separator gets a short label
    # instead of printing its full 2^n exponent vector onto the figure.
    qc = QuantumCircuit(n)
    _append_onehot_preparation(qc, offsets)
    for layer, (gamma, beta) in enumerate(zip(gammas, betas), start=1):
        # A labelled placeholder: the real circuit uses DiagonalGate, whose
        # figure would print the whole 2^n exponent vector under its name.
        qc.append(Gate(f"Phase γ{layer}", n, []), range(n))
        for qubit in range(n):
            qc.rx(2.0 * beta, qubit)
    return qc, sub


def save(circuit, name):
    os.makedirs(FIGURES, exist_ok=True)
    path = os.path.join(FIGURES, name)
    circuit.draw("mpl", fold=-1, idle_wires=False).savefig(path + ".png", dpi=180,
                                                            bbox_inches="tight")
    circuit.draw("mpl", fold=-1, idle_wires=False).savefig(path + ".svg",
                                                           bbox_inches="tight")
    print(f"  wrote {path}.png and .svg  ({circuit.num_qubits} qubits, "
          f"depth {circuit.depth()})")


def main(show_noise):
    grover, blanks = grover_display_circuit()
    print(f"Grover: {blanks} blank cells, {grover.num_qubits} qubits total "
          "(32 data + ancillas + 1 phase), measured at the end")
    save(grover, "grover_circuit")

    qaoa, sub = qaoa_display_circuit()
    print(f"QAOA: sub-problem cells {[cell for cell, _ in sub]}")
    save(qaoa, "qaoa_ansatz")

    if show_noise:
        from experiments import noise

        device = noise.kolkata_device()
        print(f"\nNoise model: {device.summary()}")
        for gate, error in sorted(device.per_gate.items()):
            print(f"  {gate:<5} mean error {error:.2e}")
        print("\nRun the full experiments with:")
        print("  python -m experiments.run_all")


if __name__ == "__main__":
    main("--noise" in sys.argv[1:])
