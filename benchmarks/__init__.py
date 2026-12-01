"""Benchmark harness for the three QuSud players.

Owner: Rayu — Quantum Experiments & Benchmarking.

``harness`` runs the classical and quantum players on fresh puzzles and
records time, correctness and search cost. ``cost`` turns those numbers into
the two comparisons the results screen shows (Grover √N vs N, QAOA
approximation ratio).
"""

from . import cost

__all__ = ["cost"]
