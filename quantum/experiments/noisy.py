# experiments/noisy.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Experiment 2 — Noisy.
#
# The same circuits as Experiment 1, run on Aer with the FakeKolkata
# calibration attached (see experiments/noise.py). The device numbers are
# printed, not assumed, so the result is reproducible.
#
# Degradation is reported as a drop from Experiment 1's baseline:
#   Grover → P(correct board) falls.
#   QAOA   → approximation ratio and P(feasible) fall, <C> rises.
#
# The QAOA circuit is the decomposed ansatz. `qaoa.build_ansatz` keeps its
# cost operator in one opaque DiagonalGate, and a noise model never reaches
# inside a dense gate — a "noisy" run of that circuit would be silently
# ideal and report zero degradation. `qaoa.build_ansatz_decomposed` emits
# the same unitary (fidelity 1.0, checked in verify_hamiltonian.py) as
# CX/rz gates that do pick up errors.
#
# Usage:  python -m experiments.noisy   (from the quantum/ directory)

from __future__ import annotations

from . import noise
from .ideal import _mean, qaoa_measured_circuit, run_grover, run_qaoa
from .problems import qaoa_suite


NOISY_SEED = 11


def main(shots: int = 2048, instances: int = 4, suite=None) -> dict:
    device = noise.kolkata_device()
    print("=" * 74)
    print("EXPERIMENT 2 — Noisy (Aer + FakeKolkata calibration)")
    print("=" * 74)
    print(f"  device: {device.summary()}")
    for gate, error in sorted(device.per_gate.items()):
        print(f"    {gate:<8} mean error {error:.4f}")

    # Use the same puzzles as Experiment 1 so the ideal/noisy columns are
    # paired per instance, not averages over different random boards.
    suite = suite if suite is not None else qaoa_suite(instances)
    ideal_grover = run_grover(shots=shots, device=device)
    ideal_qaoa = run_qaoa(suite, shots=shots, device=device)
    noisy_grover = run_grover(shots=shots, seed=NOISY_SEED, device=device, scale=1.0)
    noisy_qaoa = run_qaoa(suite, shots=shots, seed=NOISY_SEED, device=device, scale=1.0)

    print("\nGrover — Easy 4×4, 1 blank")
    print(f"  ideal  P(correct) {ideal_grover['p_correct']:.3f}  "
          f"({ideal_grover['distinct_outcomes']} distinct outcomes)")
    print(f"  noisy  P(correct) {noisy_grover['p_correct']:.3f}  "
          f"({noisy_grover['distinct_outcomes']} distinct outcomes)  "
          f"Δ {(noisy_grover['p_correct'] - ideal_grover['p_correct']) * 100:+.1f} pts")
    print(f"  noisy top bitstring {noisy_grover['top_bitstring']} "
          f"({'correct' if noisy_grover['top_board_correct'] else 'wrong'})")

    print("\nQAOA — Hard 9×9 sub-problems")
    for ideal, noisy in zip(ideal_qaoa, noisy_qaoa):
        print(f"  {len(ideal['sub_cells'])}-cell {ideal['qubits']}q: "
              f"ratio {ideal['approximation_ratio']:.3f} → {noisy['approximation_ratio']:.3f}   "
              f"P(feasible) {ideal['feasible_probability']:.3f} → "
              f"{noisy['feasible_probability']:.3f}   "
              f"<C> {ideal['expected_cost']:.2f} → {noisy['expected_cost']:.2f}")
    print(f"\n  mean ratio       {_mean(ideal_qaoa, 'approximation_ratio'):.3f} → "
          f"{_mean(noisy_qaoa, 'approximation_ratio'):.3f}")
    print(f"  mean P(feasible) {_mean(ideal_qaoa, 'feasible_probability'):.3f} → "
          f"{_mean(noisy_qaoa, 'feasible_probability'):.3f}")
    print(f"  mean P(true)     {_mean(ideal_qaoa, 'p_true_answer'):.3f} → "
          f"{_mean(noisy_qaoa, 'p_true_answer'):.3f}")

    print("\n" + "=" * 74)
    print("Degradation recorded. Experiment 3 measures how much ZNE recovers.")
    print("=" * 74)
    return {
        "device": device.summary(),
        "grover": {"ideal": ideal_grover, "noisy": noisy_grover},
        "qaoa": {"ideal": ideal_qaoa, "noisy": noisy_qaoa},
        "suite": [
            {key: instance[key] for key in ("seed", "n_qubits", "sub", "gammas", "betas")}
            for instance in suite
        ],
    }


if __name__ == "__main__":
    main()
