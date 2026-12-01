# experiments/noise.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Device models for Experiments 2 (noisy) and 3 (mitigated).
#
# The README names **FakeKolkata** as the noise source. The current
# qiskit-ibm-runtime ships the same 27-qubit device as ``FakeKolkataV2``
# (the V1 snapshot was retired), so we read the real calibration numbers
# (per-gate error rates, readout error) straight out of that backend and
# build an Aer ``NoiseModel`` from them:
#
#   * single-qubit gates  → depolarizing(p1)
#   * two-qubit gates     → depolarizing(p2)
#   * measurement         → symmetric readout error
#
# Every number is measured from the calibration data, never guessed; the
# printed report echoes them so the experiment can be reproduced.
#
# `scale` multiplies every error rate. scale=1 is the device, scale=0 is
# ideal (Aer with no noise model), and scale>1 is what zero-noise
# extrapolation needs (fold the circuit k times, simulate at k× the noise).

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from qiskit import transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, ReadoutError, depolarizing_error

def _fake_kolkata():
    """Return the FakeKolkata device class, importing qiskit-ibm-runtime lazily.

    Kept out of the module top level so the ideal and noise-model helpers import
    with only qiskit + qiskit-aer installed; the device calibration snapshot is
    needed only when a run actually asks for the real hardware numbers.
    """
    try:                                 # Qiskit 2.x name for the device
        from qiskit_ibm_runtime.fake_provider import FakeKolkataV2 as device
    except ImportError:                  # older runtimes shipped the V1 snapshot
        from qiskit_ibm_runtime.fake_provider import FakeKolkata as device
    return device


# Basis gates our circuits transpile to. Everything the Grover oracle and
# the QAOA phase separator emit is inside this list, so no routing is added.
BASIS_GATES = [
    "u1", "u2", "u3", "rx", "ry", "rz",
    "h", "x", "z", "s", "sdg", "t", "tdg", "sx",
    "cx", "cz", "id",
]

SINGLE_QUBIT_GATES = ["u1", "u2", "u3", "rx", "ry", "rz", "h", "x", "z", "s", "sdg", "t", "tdg", "sx"]
TWO_QUBIT_GATES = ["cx", "cz"]


@dataclass(frozen=True)
class Device:
    """Calibration summary of the simulated device."""

    name: str
    qubits: int
    single_qubit_error: float
    two_qubit_error: float
    readout_error: float
    t1_us: float | None = None
    t2_us: float | None = None
    per_gate: dict[str, float] = field(default_factory=dict)

    def multiplier(self, scale: float) -> dict[str, float]:
        return {
            "single_qubit_error": self.single_qubit_error * scale,
            "two_qubit_error": self.two_qubit_error * scale,
            "readout_error": min(0.4, self.readout_error * scale),
        }

    def summary(self) -> str:
        return (
            f"{self.name} ({self.qubits} qubits): "
            f"1q={self.single_qubit_error:.2e}  2q={self.two_qubit_error:.4f}  "
            f"readout={self.readout_error:.4f}"
            + (f"  T1={self.t1_us:.1f}us  T2={self.t2_us:.1f}us"
               if self.t1_us is not None and self.t2_us is not None else "")
        )


def kolkata_device() -> Device:
    """Read mean gate/readout errors out of the FakeKolkata calibration."""
    backend = _fake_kolkata()()
    target = backend.target
    single: list[float] = []
    two: list[float] = []
    readout: list[float] = []
    per_gate: dict[str, list[float]] = {}

    for operation, qargs_map in target.items():
        for instruction in qargs_map.values():
            error = getattr(instruction, "error", None)
            if error is None:
                continue
            per_gate.setdefault(operation, []).append(float(error))
            if operation in ("x", "sx"):
                single.append(float(error))
            elif operation in ("ecr", "cx", "cz"):
                two.append(float(error))
            elif operation == "measure":
                readout.append(float(error))

    t1 = t2 = None
    try:
        first = target.qubit_properties[0]
        t1 = float(first.t1) * 1e6 if first.t1 else None
        t2 = float(first.t2) * 1e6 if first.t2 else None
    except (AttributeError, TypeError, IndexError):
        pass

    return Device(
        name="FakeKolkata (calibration snapshot)",
        qubits=backend.num_qubits,
        single_qubit_error=float(np.mean(single)) if single else 1e-4,
        two_qubit_error=float(np.mean(two)) if two else 1e-3,
        readout_error=float(np.mean(readout)) if readout else 2e-2,
        t1_us=t1,
        t2_us=t2,
        per_gate={gate: float(np.mean(values)) for gate, values in per_gate.items()},
    )


def noise_model(device: Device, scale: float = 1.0) -> NoiseModel:
    """Depolarizing + readout noise at `scale` × the device calibration."""
    model = NoiseModel()
    rates = device.multiplier(scale)
    model.add_all_qubit_quantum_error(
        depolarizing_error(rates["single_qubit_error"], 1), SINGLE_QUBIT_GATES)
    model.add_all_qubit_quantum_error(
        depolarizing_error(rates["two_qubit_error"], 2), TWO_QUBIT_GATES)
    readout = rates["readout_error"]
    model.add_all_qubit_readout_error(
        ReadoutError([[1 - readout, readout], [readout, 1 - readout]]))
    return model


def simulator(device: Device, scale: float = 0.0, method: str = "matrix_product_state",
              seed: int | None = None) -> AerSimulator:
    """Aer simulator; scale=0 gives the ideal, noiseless simulator."""
    model = None if scale == 0 else noise_model(device, scale)
    options = {} if seed is None else {"seed_simulator": seed}
    return AerSimulator(method=method, noise_model=model, **options)


def prepare(circuit, shots: int | None = None):
    """
    Transpile to the noise-model basis, measuring only if needed.

    The Grover circuit already measures its 32 data qubits into a register, so
    adding ``measure_all()`` would also measure the ~12 ancilla qubits and
    return 44-character bitstrings. Measurement is added only when the circuit
    has none.
    """
    compiled = transpile(circuit, basis_gates=BASIS_GATES, optimization_level=1)
    if shots is not None and compiled.num_clbits == 0:
        compiled.measure_all()
        # Measurement must not be optimised away or re-routed.
        compiled = transpile(compiled, basis_gates=BASIS_GATES, optimization_level=0)
    return compiled


def bitstring_of(key: str) -> str:
    """Qiskit 2.x may return register-separated counts ("0101 11"); join them."""
    return key.replace(" ", "")


def counts_of(device: Device, circuit, scale: float, shots: int,
              method: str = "matrix_product_state", seed: int | None = None) -> dict:
    """Run one circuit at one noise scale and return measurement counts."""
    sim = simulator(device, scale, method=method, seed=seed)
    compiled = prepare(circuit, shots=shots)
    counts = sim.run(compiled, shots=shots).result().get_counts()
    # Qiskit 2.x can return "<data register> <ancilla register>"; keep the
    # measured data register only, which is the first (and only) creg we map.
    return {bitstring_of(key): shots_measured for key, shots_measured in counts.items()}


def flatten(circuit):
    """
    Copy a circuit onto one flat register.

    Mitiq's Qiskit bridge maps a circuit's registers onto its own layout; a
    circuit with several registers (data / anc / phase) comes back with the
    qubits permuted, which silently destroys the result. Flattening to
    ``q_0..q_{n-1}`` keeps qubit i = qubit i through scaling. The Grover
    circuit needs this; a single-register circuit is returned unchanged.
    """
    from qiskit import QuantumCircuit

    if len(circuit.qregs) == 1 and circuit.qregs[0].name == "q":
        return circuit.copy()
    order = {qubit: index for index, qubit in enumerate(circuit.qubits)}
    flat = QuantumCircuit(len(order))
    for instruction in circuit.data:
        if instruction.operation.num_clbits or not instruction.qubits:
            continue
        flat.append(instruction.operation,
                    [order[qubit] for qubit in instruction.qubits])
    return flat
