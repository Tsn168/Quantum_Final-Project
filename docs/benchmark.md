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

---

## Figures

`benchmarks/figures.py` draws the report figures from measurements already on
disk. It reads three files and writes three, and invents no number of its own:

| Reads | Writes |
| --- | --- |
| `benchmarks/reports/benchmark.json` | `docs/figures/benchmark-race.png` |
| `docs/figures/grover-sweep.json` | `docs/figures/qubit-wall.png` |
| `docs/figures/scaling.csv` | `docs/figures/scaling.png` |

From the repository root, after the harness and the Grover sweep have run:

```bash
.venv/bin/python -m benchmarks.figures
```

`benchmark-race.png` is one row of panels over the same races: time from the
shared start (log scale), correctness per solver, and searches to answer. The
human marks are drawn hollow and labelled "simulated typist", because the
harness human is the assumed typing pace, not a measurement.

`qubit-wall.png` shows circuit size against Aer's 63-qubit cap, and what the
device does to the answer: ideal P(correct) for each circuit size, the
FakeKolkata noisy point, and Mitiq's zero-noise extrapolation of it.

`scaling.png` is the 4×4 → 9×9 → 16×16 comparison. Left: Grover's oracle calls
against brute force on the 4×4 board over k empty cells, on log axes so the gap
between N and √N is the visible speed-up. Right: qubits to encode a full board
at each size against the QAOA sub-problem that actually runs, with the 27-qubit
device drawn across it. It is drawn from `scaling.csv`, which
`python -m experiments.scaling` writes; re-run that after changing anything in
`quantum/experiments/scaling.py`, then re-run `figures.py`.

A point that was not measured is absent, not interpolated: noisy sampling was
run only for the smallest circuit, and the largest is above the qubit cap, so
the figure marks that region "not measured" instead of drawing a line through
it. The script needs matplotlib, which `backend/requirements.txt` pins.

---

# Section 4.6 — Noise Experiments and Benchmarking

This is the Markdown source of the report's section 4.6, kept here so the prose
and the figures can be reviewed together. Every number is copied from the three
measurement files named in the first paragraph, not retyped from memory; if a
figure is regenerated, re-derive this section from the same files.

## What this section has to show

Three questions, in the order a reader will ask them:

1. **Can the quantum circuit even run?** A Grover circuit on the 4×4 board grows
   by roughly five qubits per empty cell it searches. At four cells it crosses
   the simulator's qubit limit, so the honest answer is a size limit, not a
   runtime.
2. **Does the answer survive the hardware?** On the ideal simulator the correct
   board is returned every time. Under a real device calibration most shots
   land on a wrong board, and error mitigation recovers only a fraction of that.
3. **Who wins the race?** The classical solver wins wall-clock time by orders of
   magnitude, while Grover needs fewer searches than brute force. Both are true;
   the section says so rather than picking the flattering one.

## The text

### 4.6. Noise Experiments and Benchmarking

All the numbers below come from three scripts that write their own JSON: the
benchmark harness (`benchmarks/harness.py`), which runs the three players on
fresh puzzles; a size sweep (`quantum/experiments/grover_sweep.py`), which builds
one Grover circuit per number of searched cells and runs it three ways — on the
ideal Aer simulator, under the FakeKolkata calibration, and through Mitiq's
zero-noise extrapolation; and the scaling analysis
(`quantum/experiments/scaling.py`), which extends the same measurements to 9×9
and 16×16. The figures read those files; no value in them was typed by hand.

The first question is where the quantum circuit stops fitting. On the 4×4 board
each cell costs two qubits, and the oracle needs helper qubits to compare cells,
so the circuit grows by about 21 qubits over the four sizes measured: 44 qubits
for one empty cell, 51 for two, 58 for three, and 65 for four. The last one is
already past the 63-qubit limit of Aer's matrix product state method, so it can
be built and counted but not simulated. This is the wall the project ran into,
and it is a wall made of qubits, not of seconds.

![Figure 12: Grover's circuit size and what noise does to the answer](figures/qubit-wall.png)

*Figure 12: Grover's circuit size and what noise does to the answer.*

Figure 13 answers the question the other way round: not what one board costs,
but how the cost grows with size. On the left, Grover's oracle calls grow as the
square root of the search space while brute force grows as the space itself, so
the gap widens from 4.0× at one empty cell to 326× at eight. On the right, a
complete 16×16 board would need 1,024 qubits, 38 times the 27-qubit device, while
a QAOA sub-problem on the same board stays at 8–16 qubits. That contrast is why
the Hard level optimizes a sub-problem instead of searching the whole board, and
it is the honest limit of what this project can claim.

![Figure 13: Search cost and qubit need as the problem grows](figures/scaling.png)

*Figure 13: Search cost and qubit need as the problem grows.*

**Table 4: Search cost and qubit need by board size**

| Board | Search space | Brute force | Grover calls | Full-board qubits | QAOA sub-problem qubits | Fits the 27-qubit device |
| --- | --- | --- | --- | --- | --- | --- |
| 4×4 (Easy) | 4^k, k ≤ 8 | 65,536 | 201 | 32 | 9 | No |
| 9×9 (Hard) | 9^81 | 10^77 | 10^38.5 | 324 | 8–13 | No |
| 16×16 | 16^256 | 10^308 | 10^154 | 1,024 | 16 | No |

The second question is what the noise does to the answer once the circuit does
run. With one empty cell the ideal simulator returns the correct board in every
shot. Under the FakeKolkata calibration that falls to 0.16, so about 84 percent
of the shots land on a wrong board, even though the most frequent bitstring is
still the right one. Mitiq's zero-noise extrapolation, fitting the folded
circuits at scales 1, 3 and 5, estimates 0.19 — only about 4 percent of the lost
accuracy comes back. At two and three empty cells the circuit is five and
seventeen times deeper, and noisy sampling of it does not finish in reasonable
time on a laptop; those points are therefore absent from the figure rather than
interpolated.

The race itself is the third question, and it is the one the game is built to
show. Across the Easy races the classical solver answered in a mean of 0.47
milliseconds using 9 rule checks, while Grover used 6 oracle calls and about 1.7
seconds of simulated circuit time. Grover's 10.7× advantage is real, but it is an
advantage in searches against brute force, not against a solver that learned
where to look. The quantum player still wins the metric the project set out to
measure and loses the stopwatch, because its qubits are simulated on the same
processor as everything else.

![Figure 14: The three-player race over six generated puzzles](figures/benchmark-race.png)

*Figure 14: The three-player race over six generated puzzles.*

On the Hard races the classical solver was correct in all 3 puzzles and QAOA in
2. QAOA never claims to return the answer: it returns a distribution over
candidate assignments, which a classical completer then finishes and checks. Its
approximation ratio, the share of the best possible expected cost that its
distribution achieves, is the honest summary of how good that distribution is.
Reading the two search-cost columns as a draw would therefore be wrong, and the
figure is drawn so that they do not look like one.

## Figure by figure

### Figure 12 — the qubit wall and the noise on top of it

Two panels, both on the number of empty cells Grover searches.

**Panel A** plots qubits per circuit as a linear axis, with the simulator's
63-qubit cap drawn as a dashed line. Each extra empty cell adds a data register
of two qubits plus oracle ancillas to check the row, column and box rules, which
is why the curve climbs steeply. The k = 4 point is drawn hollow: the circuit is
built and its qubit count is real, but it is above the cap and is never
simulated. That hollow marker is the entire argument of the figure — the project
did not run out of time, it ran out of qubits.

**Panel B** plots the probability that the measured board is the correct one.
The ideal simulator sits at 1.00, 0.96 and 1.00 for k = 1, 2 and 3. The noisy
point exists only at k = 1 (0.16), with Mitiq's extrapolated estimate (0.19)
marked beside it. The region past k = 1 is shaded and labelled "not measured",
because a noisy 51-qubit, 1,188-deep circuit does not finish in useful time on a
laptop. Leaving the gap visibly empty is deliberate: interpolating across it
would invent a trend the project never observed.

### Figure 13 — how the cost grows with size

**Panel A** is log–log. Brute force over the search space N is a straight line
with slope 1; Grover's (π/4)·√N is a straight line with slope ½. The vertical
distance between them is the speed-up, and it widens with every empty cell
searched. This is the claim the project can defend: quadratic, not exponential.

**Panel B** puts the two encodings on one axis. A full board needs 32, 324 and
1,024 qubits at 4×4, 9×9 and 16×16 — all far above the 27-qubit device. The QAOA
sub-problem stays at 9, 8–13 and 16 qubits, inside it. The gap between the two
marker series is why the Hard level optimizes a reduced problem rather than
searching the whole board.

### Figure 14 — the three-player race

Three panels over the same six generated puzzles (E1–E3 Easy, H1–H3 Hard).

**Panel A** is time on a log axis. The human bars are hollow and labelled
"simulated typist": the harness has no automated human, so that row is an assumed
typing pace, never a measurement. The classical solver's bars sit near the
bottom; the quantum bars are seconds because the circuit is simulated on the CPU.

**Panel B** is correctness, one row per board and one column per solver. Filled
means the returned board equals the unique solution.

**Panel C** is search cost, each solver in its own unit (rule checks against
oracle calls or circuit evaluations). The two columns are not directly
comparable and the figure does not pretend they are; the 10.7× annotation is
Grover against brute force, not Grover against the classical solver.

## Table 4 — what each column means

- **Search space** — the number of candidate boards. For the 4×4 board with k
  empty cells that is 4^k; the 9×9 and 16×16 entries are written as powers
  because the integers do not fit on a page.
- **Brute force / Grover calls** — searching every candidate, against
  (π/4)·√N oracle calls. The second column is derived, not measured; the
  *measured* oracle calls in a live race were 6 for 64 boards, which matches the
  formula.
- **Full-board qubits** — the encoding cost, two bits per cell on 4×4 and
  ⌈log₂ n⌉ per cell above it.
- **QAOA sub-problem qubits** — measured from the actual one-hot encodings.
- **Fits the 27-qubit device** — the FakeKolkata limit. Everything on the board
  fails it; only the sub-problem passes.

## Where the numbers come from

| Number | Source |
| --- | --- |
| 44 / 51 / 58 / 65 qubits, depths 201 / 1,188 / 3,549 / 9,447 | `docs/figures/grover-sweep.json` |
| ideal 1.000 / 0.964 / 0.996; noisy 0.157; ZNE 0.189; 4% recovered | `docs/figures/grover-sweep.json` |
| scaling curves, full-board and QAOA qubit counts | `docs/figures/scaling.csv` |
| race times, correctness, search costs | `benchmarks/reports/benchmark.json` |

To refresh this section: run `python -m experiments.grover_sweep` and
`python -m experiments.scaling` from `quantum/`, run the harness, then
`.venv/bin/python -m benchmarks.figures`, and finally
`.venv/bin/python docs/tools/insert_benchmark_figures.py "QuSud Report.docx"`,
which rewrites section 4.6 in the Word report from the same files.
