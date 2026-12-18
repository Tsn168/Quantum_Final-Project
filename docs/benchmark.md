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

`benchmarks/reports/benchmark.json`, 3 Easy + 3 Hard puzzles, seed 0, this machine:

| level | player | correct | time mean | cost mean |
| --- | --- | --- | --- | --- |
| easy | classical | 100% | 0.178 ms | 3.0 checks |
| easy | quantum (Grover) | 100% | 252 ms | 6.0 oracle calls |
| hard | classical | 100% | 58 ms | 105 checks |
| hard | quantum (QAOA) | 100% | 5,100 ms | 4,546 evaluations |

Grover found the answer on every Easy puzzle (3 blanks each, 11 qubits) at
10.7× fewer searches than brute force: 6 oracle calls for 64 possible boards.
Iterative QAOA solved all 3 Hard puzzles by itself — it fills every cell of
the board from its own measurements, with no classical completer — at a mean
of 5,099.8 ms (median 5,730 ms), 4,546 circuit evaluations and 12 qubits per
step; its per-run approximation ratios are 0.866 / 0.880 / 0.877. The 6/8
Hard figure that appears in an earlier tuning note is a comment in
`quantum/qaoa.py`, not a committed benchmark file. The numbers move run to
run because the puzzles are freshly generated every session — quote the JSON,
not this table, in the report.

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
FakeKolkata noisy points, and Mitiq's zero-noise extrapolation of them.

`scaling.png` is the 4×4 → 9×9 → 16×16 comparison. Left: Grover's oracle calls
against brute force on the 4×4 board over k empty cells, on log axes so the gap
between N and √N is the visible speed-up. Right: qubits to encode a full board
at each size against the QAOA sub-problem that actually runs, with the 27-qubit
device drawn across it. It is drawn from `scaling.csv`, which
`python -m experiments.scaling` writes; re-run that after changing anything in
`quantum/experiments/scaling.py`, then re-run `figures.py`.

A point that was not measured is absent, not interpolated: noisy sampling was
run only for k ≤ 3 and ZNE for k ≤ 2, and k = 12 is above the qubit cap, so the
figure marks that region "not measured" instead of drawing a line through it.
The script needs matplotlib, which `backend/requirements.txt` pins.

---

# Section 4.6 — Noise Experiments and Benchmarking

This is the Markdown source of the report's section 4.6, kept here so the prose
and the figures can be reviewed together. Every number is copied from the three
measurement files named in the first paragraph, not retyped from memory; if a
figure is regenerated, re-derive this section from the same files.

## What this section has to show

Three questions, in the order a reader will ask them:

1. **Can the quantum circuit even run?** A Grover circuit on the 4×4 board
   costs two data qubits per empty cell plus one flag per constrained blank,
   one flag per same-group blank pair and one phase qubit: 4, 7, 10 and 13
   qubits for one to four blanks, 24 and 39 for six and eight, and 69 for
   twelve — the first size past the simulator's 63-qubit limit. So the honest
   answer is a size limit, not a runtime.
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
each empty cell costs two data qubits, and the oracle needs helper qubits to
compare cells, so the circuit grows from 4 qubits for one empty cell to 7 for
two, 10 for three, 13 for four, 24 for six and 39 for eight. At twelve empty
cells it reaches 69 qubits, past the 63-qubit limit of Aer's matrix product
state method, so it can be built and counted but not simulated. This is the
wall the project ran into, and it is a wall made of qubits, not of seconds.

![Figure 12: Grover's circuit size and what noise does to the answer](figures/qubit-wall.png)

*Figure 12: Grover's circuit size and what noise does to the answer.*

Figure 13 answers the question the other way round: not what one board costs,
but how the cost grows with size. On the left, Grover's oracle calls grow as the
square root of the search space while brute force grows as the space itself, so
the gap widens from 4.0× at one empty cell to 326× at eight. On the right, a
complete 16×16 board would need 1,024 qubits, 38 times the 27-qubit device, while
a QAOA sub-problem on the same board stays at 16 qubits. That contrast is why
the Hard level optimizes a sub-problem instead of searching the whole board, and
it is the honest limit of what this project can claim.

![Figure 13: Search cost and qubit need as the problem grows](figures/scaling.png)

*Figure 13: Search cost and qubit need as the problem grows.*

**Table 4: Search cost and qubit need by board size**

| Board | Search space | Brute force | Grover calls | Full-board qubits | QAOA sub-problem qubits | Fits the 27-qubit device |
| --- | --- | --- | --- | --- | --- | --- |
| 4×4 (Easy) | 4^k, k ≤ 8 | 65,536 | 201 | 32 | 9 | No |
| 9×9 (Hard) | 9^81 | 10^77 | 10^38.5 | 324 | 5–11 | No |
| 16×16 | 16^256 | 10^308 | 10^154 | 1,024 | 16 | No |

The second question is what the noise does to the answer once the circuit does
run. With one empty cell the ideal simulator returns the correct board in every
shot; across the four simulated sizes its probability is 1.000, 0.962, 0.999
and 1.000 for k = 1, 2, 3 and 4. Under the FakeKolkata calibration that falls
to 0.712 for one empty cell, so about 29 percent of the shots land on a wrong
board, even though the most frequent bitstring is still the right board. It
falls to 0.140 at two empty cells and 0.019 at three. Mitiq's zero-noise
extrapolation, fitting the folded circuits at scales 1, 3 and 5, estimates
0.811 at k = 1 — about 35 percent of the lost accuracy comes back — and 0.141
at k = 2, where almost none of the gap is recovered (0.1 percent, reported as
0 percent). The circuit depths are 24, 69, 146 and 290 for k = 1 to 4. Noisy
sampling still finishes at k = 2 (about 3 s) and k = 3 (about 19 s); the noisy
run stops after k = 3 and the folded zero-noise circuits after k = 2, so the
points for k ≥ 4 are absent from the figure rather than interpolated.

The race itself is the third question, and it is the one the game is built to
show. Across the Easy races the classical solver answered in a mean of 0.178
milliseconds using 3 rule checks, while Grover used 6 oracle calls and a median
of 96 milliseconds (mean 252 ms) of simulated circuit time on the same 3-blank,
11-qubit boards. Grover's 10.7× advantage is real — 6 oracle calls for 64
possible boards, as `benchmark.json` records — but it is an advantage in
searches against brute force, not against a solver that learned where to look.
The quantum player still wins the metric the project set out to measure and
loses the stopwatch, because its qubits are simulated on the same processor as
everything else.

![Figure 14: The three-player race over six generated puzzles](figures/benchmark-race.png)

*Figure 14: The three-player race over six generated puzzles.*

On the Hard races the classical solver was correct in all 3 puzzles and
iterative QAOA in 3 of 3. QAOA fills every cell of the board from its own
measurements; there is no classical completer. Its approximation ratio, the
share of the best possible expected cost that its distribution achieves, is the
mean over the steps of each board and is the honest summary of how good each
step's distribution is. The committed run averages 4,546 circuit evaluations
per board and 5.1 seconds. Reading the two search-cost columns as a draw would
therefore be wrong, and the figure is drawn so that they do not look like one.

## Figure by figure

### Figure 12 — the qubit wall and the noise on top of it

Two panels, both on the number of empty cells Grover searches.

**Panel A** plots qubits per circuit as a linear axis, with the simulator's
63-qubit cap drawn as a dashed line. Each extra empty cell adds a data register
of two qubits plus oracle ancillas to check the row, column and box rules, which
is why the curve climbs steeply. The k = 12 point is drawn hollow: the circuit is
built and its qubit count is real, but it is above the cap and is never
simulated. That hollow marker is the entire argument of the figure — the project
did not run out of time, it ran out of qubits.

**Panel B** plots the probability that the measured board is the correct one.
The ideal simulator sits at 1.00, 0.96, 1.00 and 1.00 for k = 1, 2, 3 and 4. The
noisy points exist for k = 1, 2 and 3 (0.71, 0.14, 0.02), with Mitiq's
extrapolated estimate at k = 1 (0.81) marked beside it. The region past k = 4 is
shaded and labelled "not measured", because the noisy run and the folded ZNE
circuits stop at k = 3 and k = 2 respectively. Leaving the gap visibly empty is
deliberate: interpolating across it would invent a trend the project never
observed.

### Figure 13 — how the cost grows with size

**Panel A** is log–log. Brute force over the search space N is a straight line
with slope 1; Grover's (π/4)·√N is a straight line with slope ½. The vertical
distance between them is the speed-up, and it widens with every empty cell
searched. This is the claim the project can defend: quadratic, not exponential.

**Panel B** puts the two encodings on one axis. A full board needs 32, 324 and
1,024 qubits at 4×4, 9×9 and 16×16 — all far above the 27-qubit device. The QAOA
sub-problem stays at 9, 5–11 and 16 qubits, inside it. The gap between the two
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

**Panel C** is search cost on a log axis, each solver in its own unit (rule
checks against oracle calls or circuit evaluations), with the Easy and Hard
halves labelled. The two columns are not directly comparable and the figure
carries no ratio annotation; the 10.7× figure is Grover against brute force
(6 oracle calls for 64 boards, on the 3-blank Easy puzzles), not Grover against
the classical solver.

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
| 4 / 7 / 10 / 13 / 24 / 39 / 69 qubits, depths 24 / 69 / 146 / 290 / 2,953 / 21,912 / 517,779 | `docs/figures/grover-sweep.json` |
| ideal 1.000 / 0.962 / 0.999 / 1.000; noisy 0.712 / 0.140 / 0.019; ZNE 0.811 / 0.141 (35% / 0% of the gap) | `docs/figures/grover-sweep.json` |
| scaling curves, full-board and QAOA qubit counts | `docs/figures/scaling.csv` |
| race times, correctness, search costs | `benchmarks/reports/benchmark.json` |

To refresh this section: run `python -m experiments.grover_sweep` and
`python -m experiments.scaling` from `quantum/`, run the harness, then
`.venv/bin/python -m benchmarks.figures`, and finally
`.venv/bin/python docs/tools/refresh_benchmark_section.py QuSud-Quantum-Report.docx`,
which rewrites sections 4.5–4.7 in the Word report from the same files. The
legacy `.venv/bin/python docs/tools/insert_benchmark_figures.py QuSud-Quantum-Report.docx`
is kept for reference; section 4.8 (the speed study) stays with
`.venv/bin/python docs/tools/insert_speed_section.py QuSud-Quantum-Report.docx`.

---

# The speed study — human vs classical vs quantum

`benchmarks/speed.py` puts three families of solver on the same Sudoku boards
and measures wall-clock time: a human (cited, not measured), four classical
solvers plus brute force (measured here), and the project's full-board Grover
circuit on the Aer simulator (measured here).

From the repository root:

```bash
.venv/bin/python -m benchmarks.speed          # writes benchmarks/reports/speed.json
.venv/bin/python -m benchmarks.speed_figures  # draws docs/figures/speed-*.png
```

Tests (no Qiskit needed — the board builder, the correctness rule and the
crossover arithmetic are pure functions):

```bash
python -m unittest benchmarks.tests.test_speed
```

## What is measured, and what is not

| Family | How | Honest label |
| --- | --- | --- |
| Human | cited from published timed play | **not measured here** |
| Classical | four solvers, five including brute force | measured |
| Quantum | `grover.py` on Aer | simulator on a CPU |

The human column cites two sources because the project ran no human trials:
SudokuHint's beginner 4×4 timing benchmark (a practised solver solves a 4×4 in
under 30 s; a first attempt takes 2–5 minutes) and Ozerlyn's record of 5,204
timed games (9×9 medians from 3:59 beginner to 21:26 hard). The fastest
published time is used, which is the conservative choice when the claim is
"the machine is faster". Every row carries its `source` field in `speed.json`.

The classical column runs **four** algorithms on every board so the result is
not an artefact of choosing a slow baseline: the project's ML-ordered solver
(`ml`), Knuth's Algorithm X over the exact-cover form (`dlx`), most-constrained-
cell-first backtracking (`mrv`), and plain reading-order backtracking
(`plain`). Brute force, which tries all N boards, is measured too — it is the
algorithm Grover's quadratic speed-up is defined against.

Correctness is "a complete, rule-respecting board that keeps every given
digit", not "equals the generator's solution": with many blanks a 4×4 has
several valid completions, and demanding one of them would mark a correct
solver wrong.

## What the data says

On every board measured the classical solver is the fastest of the three, and
both machines beat the cited human time by orders of magnitude. Brute force is
the only classical baseline that is slow; the four constraint-propagating
solvers stay under 2 ms even at 4¹² = 16,777,216 boards.

The interesting question is therefore what it would take for the quantum
player to win at all. That is computed rather than guessed, because both sides
are linear in a measured cost:

```
brute force   T = N · t_check                 (t_check measured, ns/board)
Grover        T = R · (π/4)·√N · d · t_gate   (d measured depth/iteration)
N* = [ R · (π/4) · d · t_gate / t_check ]²
```

`benchmarks/speed.py` records the two assumptions well above the measurement
(`GATE_SECONDS = 100 ns`, `REPETITIONS = 10`) so the reader can move either
and see `N*` change. The computed crossover is a projection, not a measurement;
it is labelled as such in the figure title.

## Figures

| Reads | Writes |
| --- | --- |
| `benchmarks/reports/speed.json` | `docs/figures/speed-trilemma.png` |
| | `docs/figures/speed-algorithms.png` |
| | `docs/figures/speed-crossover.png` |

- **`speed-trilemma.png`** — human vs classical vs quantum, one row per board,
  log time axis. Human marks are hollow and labelled cited; the quantum marks
  are simulator effort on a CPU.
- **`speed-algorithms.png`** — the four classical solvers on one axis (all flat)
  and brute force against the best solver (the only line that climbs).
- **`speed-crossover.png`** — brute force's N against Grover's √N as wall-clock
  seconds, with the computed crossover `N*` and the search spaces that matter.
  Titled "computed, not measured".

A point that was not measured is absent, not interpolated: Grover is not
simulated above four empty cells (`--max-quantum-blanks`), so those rows carry
`quantum: null` rather than a made-up number.

## Where the speed numbers come from

| Number | Source |
| --- | --- |
| human fastest/typical/slowest, by board size | `benchmarks/reports/speed.json` → `rows[].human` |
| classical median ms and steps, per solver | `rows[].algorithms` |
| Grover ms, oracle calls, qubits, depth | `rows[].quantum` |
| crossover `N*` and its assumptions | `crossover` |

To refresh: run `python -m benchmarks.speed` then
`python -m benchmarks.speed_figures`, and finally insert the section into the
Word report with
`.venv/bin/python docs/tools/insert_speed_section.py QuSud-Quantum-Report.docx`.
