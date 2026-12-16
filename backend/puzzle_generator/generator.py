import random

from .validator import count_solutions

# Easy blank cap K. Grover searches 4^k boards with floor(pi/4 * 2^k) gate-level
# iterations on Aer, so run() time explodes with k. Measured grover.run() on
# generator-style boards (16-core desktop, Aer 0.18 statevector, 6 boards each):
#   k blanks  qubits  iterations  worst run()   mean
#   1         4       1           1.1 s*        0.4 s   (*first-call warm-up)
#   2         7-8     3           0.2 s         0.1 s
#   3         10-12   6           0.2 s         0.2 s
#   4         15-16   12          3.9 s         3.4 s
#   5         19-23   25          57.3 s        23.9 s
#   6-8       24-40   50-201      not run: k=5 already nears the 60 s race timeout
# K = 4 keeps the worst case under ~10 s; Easy boards have 3-4 blanks (12-13 clues).
EASY_MAX_BLANKS = 4


def _make_solution(size: int, rng: random.Random) -> list[list[int]]:
    box_size = int(size**0.5)
    digits = list(range(1, size + 1))
    rng.shuffle(digits)

    bands = list(range(box_size))
    rng.shuffle(bands)
    rows = [
        band * box_size + row
        for band in bands
        for row in rng.sample(range(box_size), box_size)
    ]

    stacks = list(range(box_size))
    rng.shuffle(stacks)
    columns = [
        stack * box_size + column
        for stack in stacks
        for column in rng.sample(range(box_size), box_size)
    ]
    return [
        [
            digits[
                (box_size * (row % box_size) + row // box_size + column) % size
            ]
            for column in columns
        ]
        for row in rows
    ]


def generate_puzzle(difficulty: str) -> dict[str, list[list[int]]]:
    """Generate a fresh puzzle; ``difficulty`` is ``easy`` (4x4) or ``hard`` (9x9)."""
    # Hard keeps 24-28 clues so the player starts from fewer numbers. Easy is
    # solved by full-board Grover (quantum/grover.py searches every blank, no
    # classical help), so it leaves at most EASY_MAX_BLANKS blanks.
    levels = {
        "easy": (4, (16 - EASY_MAX_BLANKS, 16 - EASY_MAX_BLANKS + 1)),
        "hard": (9, (24, 28)),
    }
    if not isinstance(difficulty, str) or difficulty.lower() not in levels:
        raise ValueError("difficulty must be either 'easy' or 'hard'.")

    size, clue_range = levels[difficulty.lower()]
    rng = random.SystemRandom()
    solution = _make_solution(size, rng)
    givens = [row[:] for row in solution]
    cells = [(row, column) for row in range(size) for column in range(size)]
    rng.shuffle(cells)
    target_clues = rng.randint(*clue_range)
    clues = size * size

    for row, column in cells:
        if clues <= target_clues:
            break
        original = givens[row][column]
        givens[row][column] = 0
        if count_solutions(givens, limit=2) == 1:
            clues -= 1
        else:
            givens[row][column] = original

    return {"givens": givens, "solution": solution}
