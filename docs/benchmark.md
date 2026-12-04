# Benchmark harness — what it measures and how to read it

Owner: Rayu (Quantum Experiments & Benchmarking)

`benchmarks/harness.py` runs the classical and quantum players on fresh
puzzles and records the three axes the project compares them on. `benchmarks/cost.py`
turns those numbers into the two comparisons the results screen shows.

---

## Run it

From the repository root:

```bash
python -m benchmarks.harness --easy 5 --hard 5 --out benchmarks/reports/run.json
```

`--easy/--hard` set how many generated puzzles to run at each level. Each run
prints a row as it completes and writes the full JSON report at the end. The
report keeps every per-run record (puzzle, per-player solution, times, costs)
and a summary block.

Tests (no Qiskit needed — the cost models and summary are pure functions):

```bash
python -m unittest benchmarks.tests.test_benchmarks
```

---

## What is measured, and what is not

| Axis | Classical | Grover | QAOA |
| --- | --- | --- | --- |
| Correctness | board equals the generator's unique solution | decoded board equals it | completed board equals it |
| Search cost | rule checks | oracle calls | circuit evaluations |
| Time | solver wall clock | Aer wall clock | Aer + COBYLA wall clock |

**The human player is simulated.** There is no automated human solver, so the
harness stands in with `simulate_human`: it assumes a typing pace of
`HUMAN_MS_PER_CELL` (1800 ms) per empty cell. Every human row is labelled
`"simulated": true` and the summary never mixes it with the measured players.
Do not quote a human time from the harness as a measurement.

**Time is shown honestly but it is not the headline.** The quantum qubits are
simulated on the CPU, so a simulated circuit is always slower in seconds than
the classical constraint solver. That is why `search_cost` — how many searches
each solver needed — is the metric the game compares, with real time shown
beside it as an honest note.

**Grover/QAOA run under the game's own caps.** Grover searches every empty
cell of the Easy board (no classical completion); the generator keeps Easy
puzzles to at most `EASY_MAX_BLANKS` (4) blanks so the gate-level simulation
fits a live race. The harness reports the cost for that whole search space,
N = 4^blanks.

---

## The two cost comparisons (`benchmarks/cost.py`)

### Grover — N vs √N

For `k` empty cells on a 4×4 board, brute force needs `N = 4^k` boards and
Grover needs `⌈(π/4)·√N⌉` oracle calls. `grover_cost(k)` returns both and the
speedup between them; `grover_payload()` adds the cost the solver measured and
a `measured_matches_theory` flag, so a mismatch is visible rather than hidden
inside a nice-looking ratio.

### QAOA — approximation ratio

QAOA returns a distribution, not a board. The ratio

```
r = (<C>worst − <C>observed) / (<C>worst − <C>optimum)
```

is 1.0 when the distribution sits on zero-cost (valid) sub-assignments and 0.0
when it is no better than the worst state. `qaoa_payload()` puts it beside the
classical solver's `checks`, so the results screen can say what QAOA's
optimizer achieved and how much search the classical solver needed — without
pretending the two numbers are the same unit.

Both payloads are exposed at `GET /game/{id}/comparison` (see
`docs/api-contract.md`).

---

## Results — one recorded run

`benchmarks/reports/benchmark.json`, 3 Easy + 3 Hard puzzles, this machine:

| level | player | correct | time mean | cost mean |
| --- | --- | --- | --- | --- |
| easy | classical | 100% | 0.47 ms | 8.7 checks |
| easy | quantum (Grover) | 100% | 1667 ms | 6.0 oracle calls |
| hard | classical | 100% | 95 ms | 81.0 checks |
| hard | quantum (QAOA) | 67% | 224 ms | 105.0 evaluations |

Grover found the answer on every Easy puzzle at 10.7× fewer searches than
brute force. QAOA found the full board on 2 of 3 Hard puzzles with a mean
approximation ratio of 0.85. Those numbers were recorded with the old hybrid
QAOA (QAOA solved one sub-problem and a classical solver completed the rest).
Hard QAOA is now iterative and fills every cell itself, with no classical
solver (6/8 boards on a later 8-puzzle check). Re-run the harness for current
figures. The numbers
move run to run because the puzzles are freshly generated every session —
re-run the harness to get the current figures, and quote the JSON, not this
table, in the report.
