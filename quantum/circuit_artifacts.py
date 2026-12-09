"""Persist circuit diagrams for successfully solved, unique puzzles."""

import hashlib
import json
from pathlib import Path
from typing import Literal


FIGURES_DIR = Path(__file__).resolve().parents[1] / "docs" / "figures"


def puzzle_fingerprint(board) -> str:
    """Return a stable identifier for a puzzle board."""
    serialized = json.dumps(board, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]


def save_circuit_png(
    circuit,
    board,
    algorithm: Literal["grover", "qaoa"],
    step: int | None = None,
) -> Path:
    """Save a circuit as a PNG, leaving an existing puzzle artifact untouched."""
    fingerprint = puzzle_fingerprint(board)
    step_suffix = f"_step_{step:02d}" if step is not None else ""
    output = (
        FIGURES_DIR / f"{algorithm}_circuite"
        / f"{algorithm}_{fingerprint}{step_suffix}.png"
    )
    if output.is_file():
        return output

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.stem}.tmp.png")
    figure = circuit.draw(output="mpl", fold=100, idle_wires=False)
    try:
        figure.savefig(temporary, dpi=120, bbox_inches="tight", format="png")
        temporary.replace(output)
    finally:
        plt.close(figure)
        temporary.unlink(missing_ok=True)
    return output
