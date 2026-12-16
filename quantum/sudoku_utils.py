# sudoku_utils.py
# Owner: Somnang
#
# Shared Sudoku helpers used by both quantum solvers (grover.py, qaoa.py).
# Kept separate so the two solvers agree on peer and validity checks.
# grover.py only uses the validity checks on its measured board; it never
# calls the classical solve()/propagate() below.

from __future__ import annotations

from math import isqrt


def box_size(size: int) -> int:
    """Side length of a box for an n x n board."""
    return isqrt(size)


def validate_board(board) -> int:
    """Return the board size, raising ValueError if the board is malformed."""
    size = len(board)
    if size == 0 or any(len(row) != size for row in board):
        raise ValueError("board must be a non-empty square matrix")
    if box_size(size) ** 2 != size:
        raise ValueError(f"board size {size} is not a perfect square")
    return size


def candidates(board, row: int, col: int) -> set[int]:
    """Digits that can legally go in (row, col) given the current board."""
    size = len(board)
    box = box_size(size)
    used = set(board[row])
    used.update(board[r][col] for r in range(size))
    box_row, box_col = (row // box) * box, (col // box) * box
    used.update(
        board[box_row + dr][box_col + dc]
        for dr in range(box)
        for dc in range(box)
    )
    used.discard(0)
    return set(range(1, size + 1)) - used


def shares_group(size: int, cell_a, cell_b) -> bool:
    """True if two cells share a row, column, or box (so they constrain each other)."""
    (ra, ca), (rb, cb) = cell_a, cell_b
    if ra == rb or ca == cb:
        return True
    box = box_size(size)
    return (ra // box) * box == (rb // box) * box and (ca // box) * box == (cb // box) * box


def propagate(board):
    """
    Fill naked singles until no more changes.

    Returns (board, filled_count). Deterministic — no guessing.
    """
    work = [row[:] for row in board]
    size = len(work)
    filled = 0
    changed = True
    while changed:
        changed = False
        for r in range(size):
            for c in range(size):
                if work[r][c] == 0:
                    options = candidates(work, r, c)
                    if len(options) == 1:
                        work[r][c] = next(iter(options))
                        filled += 1
                        changed = True
    return work, filled


def solve(board):
    """Backtracking solve (MRV ordering). Returns a full valid board or raises."""
    work, _ = propagate(board)
    size = len(work)

    def search() -> bool:
        best = None
        for r in range(size):
            for c in range(size):
                if work[r][c] != 0:
                    continue
                options = candidates(work, r, c)
                if not options:
                    return False
                if best is None or len(options) < len(best[2]):
                    best = (r, c, options)
        if best is None:
            return True
        r, c, options = best
        for value in options:
            work[r][c] = value
            if search():
                return True
            work[r][c] = 0
        return False

    if not search() or not is_valid_solution(work):
        raise ValueError("puzzle has no valid solution")
    return work


def is_valid_solution(board) -> bool:
    """True if the board is a complete, conflict-free Sudoku grid."""
    size = len(board)
    box = box_size(size)
    full = set(range(1, size + 1))
    for r in range(size):
        if set(board[r]) != full:
            return False
    for c in range(size):
        if {board[r][c] for r in range(size)} != full:
            return False
    for br in range(0, size, box):
        for bc in range(0, size, box):
            if {board[br + i][bc + j] for i in range(box) for j in range(box)} != full:
                return False
    return True


def consistent_with_givens(board, givens) -> bool:
    """True if every non-zero given cell is unchanged in `board`."""
    size = len(givens)
    return all(
        givens[r][c] == 0 or board[r][c] == givens[r][c]
        for r in range(size)
        for c in range(size)
    )
