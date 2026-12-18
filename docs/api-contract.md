# QuSud Race — API Contract

This is the agreement between the **frontend** (Reach), the **backend** (Taingchay),
the **quantum solvers** (Somnang, Rayu), and the **classical player + puzzle generator** (Nike).

If you need to change a field, change it here first and tell the team, then change the code.
The frontend has no game logic of its own: it calls the FastAPI backend
(`frontend/src/api/client.js`) and renders exactly these shapes.

---

## Conventions

- Base URL: `http://localhost:8000`
- All bodies are JSON.
- A board is a list of rows: `board[row][col]`. **`0` means an empty cell.**
- Levels: `"easy"` = 4×4 (2×2 boxes), `"hard"` = 9×9 (3×3 boxes).
- Times are in **milliseconds** (`time_ms`).
- The frontend only talks to the backend. Quantum, classical and generator code are
  Python modules the backend calls (see "Python module interfaces" below).

---

## 1. `GET /levels`

List the levels the game offers.

```json
[
  { "id": "easy", "size": 4, "box": [2, 2], "quantum_algorithm": "grover" },
  { "id": "hard", "size": 9, "box": [3, 3], "quantum_algorithm": "qaoa" }
]
```

## 2. `POST /game`

Start a new session. The backend calls the puzzle generator — a fresh puzzle every time.

Request:
```json
{ "level": "easy" }
```

Response:
```json
{
  "game_id": "a1b2c3",
  "level": "easy",
  "size": 4,
  "box": [2, 2],
  "board": [[1,0,0,4],[0,4,1,0],[0,1,4,0],[4,0,0,1]]
}
```

The solution is **never** sent to the frontend.

## 3. `POST /game/{game_id}/solve`

Run the classical and quantum players on the session's puzzle and return both results.

Response:
```json
{
  "classical": { ...SolverResult },
  "quantum":   { ...SolverResult }
}
```

## 4. `POST /game/{game_id}/submit`

The human's finished board.

Request:
```json
{ "board": [[1,2,3,4],[3,4,1,2],[2,1,4,3],[4,3,2,1]], "time_ms": 41250 }
```

Response:
```json
{ "correct": true, "time_ms": 41250 }
```

## 5. `GET /game/{game_id}/results`

Everything the results screen needs.

```json
{
  "game_id": "a1b2c3",
  "level": "easy",
  "human":     { "correct": true, "time_ms": 41250 },
  "classical": { ...SolverResult },
  "quantum":   { ...SolverResult }
}
```

## 5b. `GET /game/{game_id}/comparison`

The cost comparison the results screen's chart shows (Rayu, `benchmarks/cost.py`).
Kept separate from `/results` so that route keeps its exact shape.

Easy — Grover's √N against brute force N for the whole board: Grover searches
every empty cell (`quantum.searched_cells`, all blanks), so N = 4^blanks:

```json
{
  "level": "easy",
  "grover": {
    "metric": "oracle_calls",
    "board_size": 4,
    "empty_cells": 3,
    "search_space": 64,
    "brute_force_searches": 64,
    "quantum_searches": 6,
    "speedup": 10.67,
    "measured_searches": 6,
    "measured_matches_theory": true,
    "formula": "classical N vs Grover (π/4)·√N",
    "headline": "Grover needed 6 oracle calls for 64 possible boards; brute force needs 64. That is 10.7× fewer searches."
  },
  "classical": { "metric": "checks", "value": 7, "correct": true }
}
```

Hard — iterative QAOA's approximation ratio (mean over its steps) next to the classical solver's own cost:

```json
{
  "level": "hard",
  "qaoa": {
    "algorithm": "qaoa",
    "mode": "ideal",
    "approximation_ratio": 0.87,
    "feasible_probability": 0.22,
    "circuit_evaluations": 150,
    "sub_cells": [[4, 2], [4, 4], [4, 5], [4, 6]],
    "sub_values": [6, 8, 4, 9],
    "classical_checks": 41,
    "optimal_cost": 0.0,
    "quantum_found_the_answer": true,
    "classical_found_the_answer": true,
    "headline": "QAOA's distribution scored 0.87 of the best possible …"
  },
  "classical": { "metric": "checks", "value": 41, "correct": true }
}
```

`approximation_ratio` is 1.0 when the measured distribution sits entirely on
zero-cost (valid) sub-assignments and 0.0 when it is no better than the worst
state. It is QAOA's own quality score, not a time comparison — the quantum
qubits are simulated, so wall-clock time is not a fair race (see the footnote
on the results screen).

## 6. `WS /ws/{game_id}`

Live progress for the race panels. On connect the server sends one message per
player with its current state (`"waiting"`, `"running"`, or finished), then one
message for every change. `elapsed_ms` is time on the shared race clock.

```json
{ "event": "race_started", "level": "easy", "elapsed_ms": 0.0 }
{ "player": "quantum", "status": "running", "algorithm": "grover", "elapsed_ms": 2.8 }
{ "player": "classical", "status": "done", "reason": null, "time_ms": 3.2,
  "search_cost": { "metric": "checks", "value": 7 }, "elapsed_ms": 3.3 }
{ "player": "human", "status": "done", "correct": true, "time_ms": 41250 }
```

## Race rules (backend)

- The race clock starts when `POST /game/{id}/solve` is first called — the same moment
  the browser starts the human timer. Every `time_ms` is measured from that instant.
- Calling `/solve` again joins the running race; it does not start a new one.
- The human's `time_ms` is measured on the server; the value the browser sends is only
  used if the race was never started.
- The level picks the quantum algorithm on the server (easy → Grover, hard → QAOA).
- Quantum solvers run in a separate process with a time limit (Grover 60 s, QAOA 120 s,
  set by `QUSUD_GROVER_TIMEOUT` / `QUSUD_QAOA_TIMEOUT`). When it is exceeded the result is
  `status: "did_not_finish", reason: "timeout"`. Crashes give `reason: "error: ..."`.
- Grover searches the whole board: every empty cell, with no classical solving. It
  allocates 2 qubits per blank (givens are constants inside the oracle) and runs
  ⌊π/4·√(4^blanks)⌋ iterations, so Easy puzzles keep at most `EASY_MAX_BLANKS` = 4 blanks
  (`backend/puzzle_generator/generator.py`, where the measured runtimes are listed).
  `quantum.searched_cells` lists every blank in reading order.
- QAOA fills the whole Hard board iteratively, with no classical solving: each step runs
  QAOA on at most 12 one-hot qubits and commits digits read from its measurements. A
  dead end restarts from the givens; after the attempt/time cap the result is
  `did_not_finish`, never a wrong board. `search_cost.value` counts circuit evaluations
  across every step and attempt; `quantum.qubits`/`circuit_depth` are the largest step;
  `quantum.cost_history` is the final attempt's steps joined together.
- `grover.run()` returns `measurement_counts` keyed by full-board 32-bit bitstrings
  (encoder layout, qubit 0 rightmost; decode with `encoder.decode_bitstring`).
- Grover `measurement_counts` are parsed by the backend: only the searched cells are kept,
  in reading order, each digit d written as the 2-bit binary of d−1 (1→`00` … 4→`11`);
  the top 16 bars are sent.

---

## SolverResult

Used for both the classical and the quantum player.

```json
{
  "player": "quantum",
  "algorithm": "grover",
  "status": "done",
  "reason": null,
  "solution": [[1,2,3,4],[3,4,1,2],[2,1,4,3],[4,3,2,1]],
  "correct": true,
  "time_ms": 850,
  "search_cost": { "metric": "oracle_calls", "value": 12 },
  "quantum": {
    "mode": "ideal",
    "qubits": 8,
    "circuit_depth": 340,
    "shots": 1024,
    "measurement_counts": { "01100011": 812, "00011011": 31 },
    "cost_history": null,
    "approximation_ratio": null
  }
}
```

| Field | Type | Notes |
|---|---|---|
| `player` | `"classical"` \| `"quantum"` | |
| `algorithm` | `"ml"` \| `"grover"` \| `"qaoa"` | Which method actually ran |
| `status` | `"done"` \| `"did_not_finish"` | |
| `reason` | string \| null | e.g. `"timeout"` when `did_not_finish` |
| `solution` | board \| null | null when `did_not_finish` |
| `correct` | bool | Backend checks it against the generator's solution |
| `time_ms` | number | Real wall-clock time, shown honestly (quantum is simulated) |
| `search_cost.metric` | `"checks"` \| `"oracle_calls"` \| `"circuit_evaluations"` | The headline comparison |
| `search_cost.value` | int | How many rule checks / oracle calls / circuit runs were needed |
| `quantum` | object \| null | **null for the classical player** |
| `quantum.mode` | `"ideal"` \| `"noisy"` \| `"mitigated"` | Labels the charts |
| `quantum.measurement_counts` | `{bitstring: count}` \| null | Grover histogram (easy) |
| `quantum.cost_history` | number[] \| null | QAOA cost per optimizer iteration (hard) |
| `quantum.approximation_ratio` | number \| null | QAOA only |
| `sub_cells` | `[[r, c], ...]` \| null | QAOA only: every cell QAOA committed, in commit order (all blanks on success) |
| `sub_values` | number[] \| null | QAOA only: the digits it committed, same order |
| `steps` | int \| null | QAOA only: QAOA sub-problems run in the final attempt |
| `attempts` | int \| null | QAOA only: whole-board attempts (restarts from the givens after a dead end) |
| `optimal_cost` | number \| null | QAOA only: the cost Hamiltonian's minimum (0) |
| `feasible_probability` | number \| null | QAOA only: share of shots on valid sub-assignments (mean over steps) |

**Why `search_cost` is the headline:** the game compares how many searches each player
needs (classical brute force ~N vs Grover ~√N). Real time is also shown, but a simulated
quantum circuit is slower in seconds — we say so on the results screen.

---

## Python module interfaces

What the backend expects to import. Each function returns plain dicts/lists (JSON-ready).

```python
# puzzle_generator/generator.py   (Nike)
def generate_puzzle(level: str) -> dict:
    """Returns {"board": [[...]], "solution": [[...]], "size": int, "box": [r, c]}.
    Board uses 0 for empty cells and has exactly one solution."""

# classical_ml/solver.py          (Nike)
def solve(board: list[list[int]], box: tuple[int, int]) -> dict:
    """Returns a SolverResult with player="classical" and quantum=None."""

# quantum/grover.py               (Somnang)
def run(board: list[list[int]], box: tuple[int, int], mode: str = "ideal") -> dict:
    """Easy level. Returns a SolverResult with algorithm="grover",
    search_cost.metric="oracle_calls" and quantum.measurement_counts filled."""

# quantum/qaoa.py                 (Somnang + Rayu)
def run(board: list[list[int]], box: tuple[int, int], mode: str = "ideal") -> dict:
    """Hard level. Returns a SolverResult with algorithm="qaoa",
    search_cost.metric="circuit_evaluations" and quantum.cost_history filled.

    Rayu's cost Hamiltonian lives in quantum/qaoa_hamiltonian.py;
    `build_hamiltonian(sub, size)` is what scores every basis state."""
```

The cost comparisons on top of these shapes are pure functions in
`benchmarks/cost.py` (`grover_payload`, `qaoa_payload`, `results_screen_payload`);
they take a SolverResult and return the `/comparison` block above. The benchmark
harness in `benchmarks/harness.py` runs both players on fresh puzzles and writes
the same numbers to JSON.

The backend fills `time_ms` and `correct` if a solver leaves them out.
