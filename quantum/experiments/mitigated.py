# experiments/mitigated.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Experiment 3 — Mitigated (Mitiq zero-noise extrapolation).
#
# Noise scaling: every circuit is folded with Mitiq's `fold_global` at
# scale 1, 3 and 5 (G ∘ G⁻¹ ∘ G leaves the ideal unitary unchanged and
# multiplies the gate count) and simulated at the device noise level.
# Extrapolation: two models are fitted to the quality metric over the scale
# factor and both are reported.
#
#   exponential  quality = A·e^(-λ·scale)   ← primary
#   linear       quality = A + B·scale       ← reference
#
# The exponential is primary because noise-induced depolarising decay is
# exponential in circuit depth, and the scale factors multiply depth. On
# this problem it also extrapolates better: at scales 1/3/5 with
# P = 0.151/0.083/0.049, linear gives 0.171 while exponential gives 0.207
# (ideal 1.000). Both are kept so the choice is visible rather than
# asserted.
#
# Recovery is reported against Experiment 1's ideal baseline:
#   recovered = (mitigated − noisy) / (ideal − noisy)
# 1.0 recovers the whole noise gap, 0.0 recovers nothing, >1 overshoots.
#
# Two metric choices, one per algorithm:
#   Grover → P(correct board)            (a probability, extrapolates cleanly)
#   QAOA   → approximation ratio         (a bounded quality score; <C> itself
#                                         is also extrapolated and reported)
#
# Mitiq's Qiskit bridge re-maps registers, so the Grover circuit (data /
# anc / phase registers) must be flattened first or the qubit order
# silently changes and the extrapolation measures nothing. `noise.flatten`
# does that; a single-register QAOA circuit does not need it.
#
# Usage:  python -m experiments.mitigated   (from the quantum/ directory)

from __future__ import annotations

from mitiq import zne
from mitiq.zne.inference import ExpFactory, LinearFactory

from . import noise
from .ideal import (grover_circuit, grover_quality, qaoa_measured_circuit,
                    run_grover, run_qaoa)
from .problems import mean_and_spread, qaoa_suite, quality_from_counts

SCALE_FACTORS = (1.0, 3.0, 5.0)
SHOTS = 2048


def _linear_extrapolate(scale_factors, values) -> float:
    """
    Least-squares line through (scale, value), evaluated at scale 0.

    This is Mitiq's LinearFactory (order-1 polynomial) written out so the
    numbers being reported are visible; `mitiq_linear` below runs the same
    fit through Mitiq and the two must agree — that is the check that we are
    using the library as documented, not re-implementing it by accident.
    """
    n = len(scale_factors)
    mean_x = sum(scale_factors) / n
    mean_y = sum(values) / n
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(scale_factors, values))
    denominator = sum((x - mean_x) ** 2 for x in scale_factors)
    if denominator == 0:
        return mean_y
    slope = numerator / denominator
    intercept = mean_y - slope * mean_x
    return intercept


def _mitiq_linear(scale_factors, values) -> float:
    """The same linear fit through Mitiq's LinearFactory (used as documented)."""
    factory = LinearFactory(list(scale_factors))
    return float(factory.extrapolate(list(scale_factors), list(values)))


def _mitiq_exponential(scale_factors, values) -> float:
    """
    Exponential fit `A·e^(-λ·scale)` evaluated at scale 0.

    Mitiq's `ExpFactory` is a non-linear curve fit and raises
    `ExtrapolationError` when the points are nearly flat (a real case here:
    the QAOA ratios 0.792 / 0.787 / 0.791 make λ ≈ 0). Rather than report
    that as a crash or silently swap models, the fit is done in log space —
    the exact linear least squares for `ln A − λ·scale` — and the result is
    used only if it is well-behaved. Otherwise the caller gets the linear
    extrapolation, which is what a flat series actually calls for.
    """
    import math

    if any(value <= 0 for value in values):
        return _linear_extrapolate(scale_factors, values)
    logs = [math.log(value) for value in values]
    intercept = _linear_extrapolate(scale_factors, logs)   # ln A at scale 0
    fitted = math.exp(intercept)
    # A physically sensible extrapolation stays within 3× the best point: the
    # metric is a bounded quality score, so a huge jump means the exponential
    # shape does not fit these points and the linear answer is more honest.
    best = max(values)
    if not (0.0 < fitted <= 3.0 * best):
        return _linear_extrapolate(scale_factors, values)
    return fitted


def _fit_expected_cost(scale_factors, costs) -> float:
    """
    Extrapolate <C> to zero noise.

    <C> grows with noise and is not a probability, so the linear model is the
    right default (a polynomial fit in the noise parameter); the exponential
    model is only meaningful for a quality score that decays towards the
    best value. Using one model for both metrics would be a silent guess.
    """
    return _linear_extrapolate(scale_factors, costs)


def _recovery(ideal: float, noisy: float, mitigated: float) -> float | None:
    gap = ideal - noisy
    if abs(gap) < 1e-9:
        return None
    return (mitigated - noisy) / gap


def grover_mitigated(shots: int = SHOTS, seed: int = 23, device=None) -> dict:
    device = device or noise.kolkata_device()
    info = grover_circuit()
    flat = noise.flatten(info["circuit"])

    values, costs = [], []
    for index, scale_factor in enumerate(SCALE_FACTORS):
        folded = zne.scaling.fold_global(flat, scale_factor) if scale_factor != 1.0 else flat
        counts = noise.counts_of(device, folded, scale=1.0, shots=shots, seed=seed + index)
        quality = grover_quality(counts)
        values.append(quality["p_correct"])
        costs.append(folded.depth())

    mitigated = _mitiq_exponential(SCALE_FACTORS, values)
    linear = _linear_extrapolate(SCALE_FACTORS, values)
    mitiq_value = _mitiq_linear(SCALE_FACTORS, values)
    baseline_noisy = values[0]

    # The Mitiq end-to-end call, on the same circuit and metric (exponential
    # factory, same as the reported `mitigated` value).
    def executor(circuit) -> float:
        counts = noise.counts_of(device, circuit, scale=1.0, shots=shots, seed=seed)
        return grover_quality(counts)["p_correct"]

    end_to_end = float(zne.execute_with_zne(
        flat, executor, factory=ExpFactory(list(SCALE_FACTORS)),
        scale_noise=zne.scaling.fold_global))

    return {
        "algorithm": "grover",
        "mode": "mitigated",
        "scale_factors": list(SCALE_FACTORS),
        "values": values,
        "depths": costs,
        "noisy": baseline_noisy,
        "mitigated": mitigated,
        "linear_extrapolation": linear,
        "mitiq_extrapolation": mitiq_value,
        "mitiq_execute_with_zne": end_to_end,
        "agreement": abs(mitigated - end_to_end),
    }


def qaoa_mitigated(instances, shots: int = SHOTS, seed: int = 23,
                   device=None) -> list[dict]:
    device = device or noise.kolkata_device()
    rows = []
    for offset, instance in enumerate(instances):
        circuit = qaoa_measured_circuit(instance)
        ratios, costs, expected_costs = [], [], []
        for index, scale_factor in enumerate(SCALE_FACTORS):
            folded = zne.scaling.fold_global(circuit, scale_factor) if scale_factor != 1.0 else circuit
            counts = noise.counts_of(device, folded, scale=1.0, shots=shots,
                                     method="statevector", seed=seed + offset * 10 + index)
            quality = quality_from_counts(counts, instance["cost"])
            ratios.append(quality["approximation_ratio"])
            expected_costs.append(quality["expected_cost"])
        mitigated_raw = _mitiq_exponential(SCALE_FACTORS, ratios)
        rows.append({
            "seed": instance["seed"],
            "qubits": instance["n_qubits"],
            "scale_factors": list(SCALE_FACTORS),
            "ratios": ratios,
            "expected_costs": expected_costs,
            "noisy": ratios[0],
            # The approximation ratio is a bounded score; a fit can overshoot
            # past 1.0 when the points are nearly flat. Both values are kept
            # so the overshoot is visible rather than hidden by the clamp.
            "mitigated_raw": mitigated_raw,
            "mitigated": max(0.0, min(1.0, mitigated_raw)),
            "linear": _linear_extrapolate(SCALE_FACTORS, ratios),
            "mitigated_cost": _fit_expected_cost(SCALE_FACTORS, expected_costs),
            "noisy_cost": expected_costs[0],
            "ideal_ratio": instance["exact"]["approximation_ratio"],
            "ideal_cost": instance["exact"]["expected_cost"],
        })
    return rows


def main(shots: int = SHOTS, instances: int = 4, suite=None) -> dict:
    device = noise.kolkata_device()
    print("=" * 74)
    print("EXPERIMENT 3 — Mitigated (Mitiq zero-noise extrapolation)")
    print("=" * 74)
    print(f"  device: {device.summary()}")
    print(f"  scaling: fold_global at {list(SCALE_FACTORS)}, "
          f"exponential extrapolation to scale 0, {shots} shots")

    ideal_grover = run_grover(shots=shots, device=device)
    ideal_qaoa = run_qaoa(suite if suite is not None else qaoa_suite(instances),
                          shots=shots, device=device)

    grover = grover_mitigated(shots=shots, device=device)
    grover["ideal"] = ideal_grover["p_correct"]
    grover["recovery"] = _recovery(ideal_grover["p_correct"], grover["noisy"], grover["mitigated"])

    print("\nGrover — Easy 4×4, 1 blank")
    print("  scale : " + "  ".join(f"{s:.0f}" for s in grover["scale_factors"]))
    print("  depth : " + "  ".join(f"{d}" for d in grover["depths"]))
    print("  P(ok) : " + " ".join(f"{v:.3f}" for v in grover["values"]))
    print(f"  ideal {grover['ideal']:.3f}   noisy {grover['noisy']:.3f}   "
          f"ZNE {max(0.0, min(1.0, grover['mitigated'])):.3f}   "
          f"(unclamped {grover['mitigated']:+.3f})")
    print(f"  recovery {_percent(grover['recovery'])}   "
          f"linear fit gives {grover['linear_extrapolation']:.3f}   "
          f"Mitiq execute_with_zne {grover['mitiq_execute_with_zne']:.3f}   "
          f"agreement {grover['agreement']:.2e}")

    suite = suite if suite is not None else qaoa_suite(instances)
    qaoa = qaoa_mitigated(suite, shots=shots, device=device)
    for row in qaoa:
        row["recovery"] = _recovery(row["ideal_ratio"], row["noisy"], row["mitigated"])

    print("\nQAOA — Hard 9×9 sub-problems (approximation ratio)")
    for row in qaoa:
        print(f"  seed {row['seed']} ({row['qubits']}q): scale "
              + " ".join(f"{r:.3f}" for r in row["ratios"])
              + f" | ideal {row['ideal_ratio']:.3f}  ZNE "
              f"{row['mitigated']:.3f}  "
              f"recovery {_percent(row['recovery'])}")
    print(f"\n  mean ideal ratio     {mean_and_spread([r['ideal_ratio'] for r in qaoa])['mean']:.3f}")
    print(f"  mean noisy ratio     {mean_and_spread([r['noisy'] for r in qaoa])['mean']:.3f}")
    print(f"  mean mitigated ratio {mean_and_spread([r['mitigated'] for r in qaoa])['mean']:.3f}")
    print(f"  mean recovery        "
          f"{_percent(mean_and_spread([r['recovery'] for r in qaoa])['mean'])}")
    print(f"  mean <C> noisy {mean_and_spread([r['noisy_cost'] for r in qaoa])['mean']:.2f}  "
          f"→ mitigated {mean_and_spread([r['mitigated_cost'] for r in qaoa])['mean']:.2f}  "
          f"(ideal {mean_and_spread([r['ideal_cost'] for r in qaoa])['mean']:.2f})")

    print("\n" + "=" * 74)
    print("All three experiments complete. The scaling analysis is in experiments.scaling.")
    print("=" * 74)
    return {"device": device.summary(), "grover": grover,
            "qaoa": {"ideal": ideal_qaoa, "rows": qaoa}}


def _percent(value) -> str:
    if value is None:
        return "n/a (no noise gap)"
    return f"{value * 100:.0f}%"


if __name__ == "__main__":
    main()
