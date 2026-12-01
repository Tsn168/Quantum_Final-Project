# experiments/__init__.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Experiments 1–3 (ideal / noisy / mitigated) for both quantum players,
# plus the scaling analysis. Each module has a ``main()`` that prints a
# readable report and returns a JSON-ready dict, so the same numbers can be
# shown on the results screen or pasted into the final report.
#
# Modules are imported lazily so a partial checkout (or importing just the
# noise model) never fails on a sibling that does not exist yet.

from importlib import import_module
import os
import sys

# The experiments import both the quantum modules (flat imports) and the
# backend package (``backend.puzzle_generator``). Make both resolvable
# whether this package is imported from the repo root or from quantum/.
_QUANTUM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_QUANTUM_DIR)
for _path in (_REPO_ROOT, _QUANTUM_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

__all__ = ["ideal", "noise", "noisy", "mitigated", "scaling"]


def __getattr__(name: str):
    if name in __all__:
        return import_module(f".{name}", __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
