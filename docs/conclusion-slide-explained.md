# Conclusion slide — full explanation

A walkthrough of every claim on the QuSud conclusion slide: what it means, where
the number comes from, and where the slide and the repository disagree.

Owner: Rayu (Quantum Experiments & Benchmarking).

---

## The headline

> Quantum search really needs **fewer searches** (6 vs 64 on the 3-blank Easy
> board; 12 vs 256 at 4 blanks), but qubits and noise still limit it today.

**What the two numbers mean.** The live game now searches the **whole board**:
every empty cell gets two data qubits, givens are fixed constants in the
oracle, and no classical solver fills any cell. On the 3-blank Easy puzzles in
the committed benchmark there are 4³ = **64 possible boards**; Grover needs
6 oracle calls, so the ratio is **10.7×**. At four blanks there are 4⁴ = **256
possible boards** and (π/4)·√256 = **12 oracle calls**, **21.3×**.

**Where it comes from.** `docs/figures/scaling.csv`, the `grover` rows:

| k (empty cells) | search space | brute force | Grover calls | speed-up | qubits |
| --- | --- | --- | --- | --- | --- |
| 3 | 64 | 64 | **6** | 10.7× | 10 |
| 4 | 256 | 256 | **12** | 21.3× | 13 |
| 8 | 65,536 | 65,536 | 201 | 326× | 39 |

The 3-blank row matches what the committed benchmark actually ran —
`benchmarks/reports/benchmark.json`: 6 oracle calls for 64 boards, 11 qubits
(the race circuit reports one qubit more than the sweep's 10), on all three
Easy puzzles.

**What "but" means.** Fewer searches does not mean *faster*, and it does not mean
*bigger puzzles*. The four-blank circuit is **13 qubits** (`grover-sweep.json`),
not the 65 the earlier hybrid encoding needed. On a noisy device the answer
collapses from 1.000 to **0.712** at one blank — about 29 percent of the shots
land on a wrong board — then to **0.140** at two and **0.019** at three; zero-noise
extrapolation recovers **0.811** at one blank (about 35 percent of the gap) and
**0.141** at two (0 percent). The advantage is real but narrow: won on one axis,
cancelled on two others. That is exactly why the project compares three axes
instead of only timing.

**Note on the live game.** The game does not select cells: Grover searches
**every** empty cell. The Easy generator caps the board at
`EASY_MAX_BLANKS` = 4 blanks (12–13 clues, `backend/puzzle_generator/generator.py`)
so the gate-level simulation finishes inside the 60 s race limit; the committed
race happened to draw 3 blanks on all three Easy puzzles (11 qubits, 64 boards,
6 oracle calls). The sweep measures the four-blank case at 13 qubits.

---

## Challenges — what broke, and what fixed it

### Qubit wall

**Claim:** 12 empty cells need 69 qubits (simulator max 63). Fix: qubits only
for empty cells.

**What happened.** Each empty 4×4 cell costs 2 data qubits. On top of that the
oracle needs one flag qubit per constrained blank, one per same-group blank pair,
plus a phase qubit. The earlier hybrid encoding that put helper structure around
a few chosen cells exceeded Aer's matrix-product-state cap of **63**; the current
encoding puts only the empty cells in superposition and hardwires the givens as
constants, so four cells cost **13 qubits** and twelve cost **69** — the first
size past the cap. Measured sizes (`docs/figures/grover-sweep.json`):

| empty cells | qubits | depth | oracle calls | what ran |
| --- | --- | --- | --- | --- |
| 1 | 4 | 24 | 1 | ideal, noisy, ZNE |
| 2 | 7 | 69 | 3 | ideal, noisy, ZNE |
| 3 | 10 | 146 | 6 | ideal, noisy |
| 4 | 13 | 290 | 12 | ideal |
| 6 | 24 | 2,953 | 50 | built, not simulated |
| 8 | 39 | 21,912 | 201 | built, not simulated |
| 12 | **69** | 517,779 | 3,216 | built, above the 63-qubit cap |

**Why the fix works.** Only the empty cells go into superposition; the given
digits are compared against constants inside the oracle and never searched. No
classical solver fills the rest: the circuit searches every blank, so k = 4 is
13 qubits and k = 12 (69 qubits) is the first size past the cap. It is a real
encoding choice, not a workaround — the quantum player decides every cell the
puzzle leaves empty.

**Honest framing for the slide.** At twelve blanks the wall is made of qubits,
not seconds: the circuit is built and counted but cannot be simulated. The
race's four-blank cap is a different, time-only limit — it keeps the
gate-level simulation inside the 60 s timeout, not because the circuit could
not be built.

### Server freeze

**Claim:** one long circuit blocked the race. Fix: own process with a 60 s / 120 s
limit.

**What happened.** A Grover simulation keeps the CPU busy for seconds. Run inside
the FastAPI request handler, it blocks the event loop, so *every* player's
request stalls — including the human's — until the circuit finishes. One slow
circuit would freeze the whole game.

**Why the fix works.** The solvers run in a **separate process** with a time
limit: 60 s for Easy, 120 s for Hard. If the limit is hit, the process is killed
and the quantum player is marked `did_not_finish`. The human and classical
results still render, so a single slow circuit degrades one panel instead of
breaking the race (report §4.7).

### QAOA needed help

**Claim:** the first version let a classical solver finish the board. Fix:
iterative QAOA fills it alone.

**Why this mattered.** QAOA only ever decides a small sub-problem — a group of
cells in one row, column or box, at most 12 one-hot qubits. Something has to
fill the rest of the 9×9 board. If that something is a full classical solver,
then a "QAOA win" is really a classical win wearing a quantum hat, and the
comparison is meaningless.

**The fix.** `quantum/qaoa.py` now runs **iterative QAOA**: each step picks a
small sub-problem (`select_step_cells`: cells with one candidate first,
otherwise a whole row / column / box that fits the 12-qubit budget plus the
most constrained cells coupled to it), encodes each cell one-hot over its
candidates, runs QAOA, measures, and commits only the cells whose digit agrees
across every feasible (zero-cost) measured sample. It repeats until the board
is full. A wrong commit leaves an empty cell with no candidate; the attempt
restarts from the givens, and after the attempt or time cap the player reports
`did_not_finish` — never a wrong board. No classical solver fills any cell.

The committed benchmark has 3 Hard boards: iterative QAOA solved **3 of 3**
correct, mean 5,099.8 ms (median 5,730 ms), mean 4,546 circuit evaluations,
12 qubits per step, approximation ratios 0.866 / 0.880 / 0.877. The older
"6 of 8" figure is a tuning comment in `quantum/qaoa.py` only; no committed
benchmark file records an 8-board run.

---

## Limitations — the negatives, stated plainly

### "Only tested on a simulator with FakeKolkata noise, which cut Grover's accuracy from 1.00 to 0.15"

**Correct in direction, and it is the most important limitation on the slide —
but the second number is from the old encoding.**

The noise model is not invented: `quantum/experiments/noise.py` reads the real
FakeKolkata calibration at run time — 1-qubit error 3.2×10⁻⁴, 2-qubit error
1.1×10⁻², readout 1.2 %, T1 121 µs, T2 29 µs — and applies it as depolarizing
plus readout error.

Under the current full-board encoding, `docs/figures/grover-sweep.json` (1024
shots) records:

| k | ideal P(correct board) | noisy (FakeKolkata) | Mitiq ZNE |
| --- | --- | --- | --- |
| 1 | **1.000** | **0.712** | 0.811 (35 % of the gap) |
| 2 | 0.962 | 0.140 | 0.141 (0 %) |
| 3 | 0.999 | 0.019 | — |
| 4 | 1.000 | — | — |

The sweep stops at k = 3 for noise (k = 3 alone takes about 20 s); the k = 4
noisy point and the k ≥ 3 ZNE points are absent from the figure, not
interpolated.

**There is a second file with slightly different numbers.** `docs/experiments.json`
runs a 1-blank, 4-qubit, 24-deep circuit at 2048 shots (a different seed) and
records ideal **1.000** → noisy **0.728**, extrapolated **0.862**, recovery
**49 %** (written up in `docs/experiments.md`). The sweep uses 1024 shots and
gives 0.712 / 0.811 / 35 %. Both are correct; they are different seeds and shots.
Quote whichever file you are showing; do not mix them, and do not reuse the old
0.15 from the earlier hybrid circuit.

Two details worth being able to defend:

- **The top bitstring is still correct at k = 1 and k = 2.** The probability
  collapses, but the most frequent outcome still decodes to the right board
  (the noisy sweep rows record `top_board_correct: true` for k = 1 and k = 2;
  at k = 3 it is false). That is why the game's "take the most frequent shot"
  strategy keeps working at 0.712 and 0.140.
- **Mitigation helps at shallow depth only.** Zero-noise extrapolation recovers
  (0.811 − 0.712)/(1.000 − 0.712) ≈ **35 %** of the lost accuracy at k = 1 and
  essentially nothing at k = 2 (0.1 %, reported as 0 %). At this depth, noise is
  the dominant signal rather than a small perturbation to subtract.

**Caveat about the exact number.** The slide says 0.15; that predates the
current encoding. `docs/figures/grover-sweep.json` records **0.712** at k = 1
and `docs/experiments.json` records **0.728**. Quote whichever file you show.

### "QAOA solved only 6 of 8 Hard boards"

**Superseded by the committed benchmark.**

The committed benchmark — `benchmarks/reports/benchmark.json`, 3 Easy + 3 Hard,
seed 0, regenerated 2026-12-18 — contains **3** Hard boards, and iterative QAOA
solved **3 of 3** (100 %), with no did-not-finish. The "6 of 8" figure exists
only as a tuning comment in `quantum/qaoa.py`; no file in the repo records an
8-board run (there is no `benchmark-hard8.json`).

| | committed benchmark | tuning comment in qaoa.py |
| --- | --- | --- |
| Hard boards | 3 | 8 |
| QAOA correct | 3 | 6 |
| rate | 100 % | 75 % |

**What to do.** Quote the committed benchmark: **3 of 3** Hard boards, iterative
QAOA, mean 5.1 s, mean 4,546 circuit evaluations. Do not present 6 of 8 as a
committed result.

### "Its Rx mixer drifts out of valid digits, so boards end as *did not finish*"

**The mechanism is real and correctly described; the committed run has zero
did-not-finish.**

QAOA uses a **one-hot encoding**: to say "this cell holds the digit 5", exactly
one qubit in that cell's group is set to `|1⟩` and the rest to `|0⟩`. The allowed
states are therefore `100`, `010`, `001` — one and only one.

The mixer is supposed to explore candidate assignments. An **Rx rotation**
rotates each qubit independently, which does **not** preserve the one-hot
property: probability leaks onto `000` (no digit chosen) and `110` (two digits
chosen at once). Those are invalid Sudoku assignments, so the optimizer spends
its effort on states that cannot be a solution, and the returned values may not
be usable digits at all. This limits the iterative solver at the race depth
p = 1 (with 3 SPSA restarts, because the optimizer at p = 1 often settles at
β ≈ π/2 where the mixer leaks; another restart usually finds β ≈ 0). When the
selected values cannot be placed, the commit is rejected and the attempt
restarts from the givens; after the cap the player is marked `did_not_finish`.

**The stated fix is the correct one.** An **XY mixer** rotates probability
*within* each cell's group in a way that conserves Hamming weight, so the walk
stays inside the valid one-hot subspace. This is the standard fix in the QAOA
literature, and of everything on the slide it targets the actual defect rather
than a symptom.

**On the count.** The committed run has **0 did-not-finish out of 3** Hard
boards. The failure mode is real (the tuning note in `quantum/qaoa.py` records
0/5 for an earlier single-row/column/box selection), but the committed
benchmark did not hit it.

### "Easy is tiny: at most 4 empty cells (256 boards), so the classical solver still wins on time"

**True, and the fairest sentence on the slide.**

| | Easy mean time | Hard mean time |
| --- | --- | --- |
| Classical solver | **0.178 ms** (median 0.175 ms) | **58 ms** |
| Quantum (simulated) | **252 ms** (median 96 ms) | **5,100 ms** (median 5,730 ms) |

On the committed Easy races the classical solver used 3 rule checks and Grover
6 oracle calls (11 qubits, 3 blanks each). On Hard, the classical solver used
a mean of 104.7 rule checks against QAOA's 4,546 circuit evaluations.

The quantum player loses the stopwatch by three orders of magnitude — because
its qubits are *simulated on the same CPU* as everything else. This is why the
project compares `search_cost` (how many candidates each solver had to inspect)
as the headline metric, and shows wall-clock time beside it as an honest note
rather than as a result.

---

## Future work — what to do next

### "Run Grover on a real IBM chip with qiskit-ibm-runtime and compare with FakeKolkata"

**Right direction, and the small circuits now actually fit.**

The k = 1 circuit is **4 qubits** and fits the 27-qubit device; k = 2, 3, 4 and
6 are 7, 10, 13 and 24 qubits and fit by qubit count too. k = 8 is 39 qubits and
needs a larger chip. A real-hardware run still has to **transpile** the circuit
to the device's coupling map (the oracle is a chain of multi-controlled gates),
so gate count and depth will grow. Expect the real result to be **worse** than
FakeKolkata, not better: FakeKolkata is a static calibration snapshot, while a
live device drifts between calibration and job execution, and queue time adds
decoherence. The comparison is still worth making — just aim it at "how close
is the model?", not "does hardware help?". The FakeKolkata baseline under the
current encoding is 0.712 at k = 1 (sweep) / 0.728 (`experiments.json`).

### "Swap the Rx mixer for an XY mixer, so QAOA keeps valid digits and solves more Hard boards"

**The strongest item on the slide.** It names a specific defect, a specific fix,
and a testable outcome. If one change is made before the next presentation, make
this one — it converts a limitation into a before/after result. It would also
cut the restarts the race currently needs at p = 1.

### "Save every race result, so we compare players over many games, not one round"

**Correct.** The committed benchmark rests on 3 Hard boards; storing every race
would let the 100 % success rate be stated with a larger sample, and would let
the search-cost comparison rest on more than three puzzles.

---

## Summary table — claim, verdict, evidence

| Slide claim | Verdict | Evidence |
| --- | --- | --- |
| 6 vs 64 searches on the 3-blank Easy board (10.7×) | ✅ measured | `benchmark.json` (3 blanks, 6 oracle calls); `scaling.csv` k=3 |
| 12 vs 256 searches at 4 blanks (21.3×) | ✅ measured | `scaling.csv`, k=4 row |
| 4 empty cells cost 13 qubits; 12 cells cost 69, cap 63 | ✅ measured | `grover-sweep.json` |
| One circuit froze the server | ✅ design fact | `game_engine.py` subprocess + timeout |
| Noise cut Grover 1.00 → 0.15 | ⚠️ updated — 1.000 → **0.712** (sweep) / **0.728** (`experiments.json`); 0.019 at k=3 | `grover-sweep.json`, `experiments.json` |
| ZNE recovers only a few percent | ⚠️ updated — 35 % of the gap at k=1 (0.811), 0 % at k=2; 49 % in `experiments.json` | `grover-sweep.json`, `experiments.md` |
| QAOA solved 6 of 8 Hard boards | ❌ superseded — committed benchmark **3 of 3**; 6/8 is a tuning comment only | `benchmark.json`, `quantum/qaoa.py` |
| 2 boards ended did-not-finish | ❌ superseded — committed run **0 of 3** | `benchmark.json` |
| Rx mixer drifts out of valid digits | ✅ mechanism correct | one-hot encoding vs. independent rotation |
| Classical solver wins on time | ✅ measured | 0.178 ms vs 252 ms (Easy); 58 ms vs 5,100 ms (Hard) |
| Easy has at most 4 empty cells | ✅ generator cap | `EASY_MAX_BLANKS = 4` (12–13 clues); committed race 3 blanks each |

---

## If you want a larger sample

The committed benchmark already backs the slide's Hard claim (3 of 3 with
iterative QAOA), so no extra run is needed. If you want more than three boards,
`--hard 8` is a valid harness option:

```bash
# optional: 8 Hard boards for a larger sample than the committed 3
.venv/bin/python -m benchmarks.harness --skip-easy --hard 8 \
    --out benchmarks/reports/benchmark-hard8.json
```

That file does not exist yet; if you run it, quote the counts it reports next to
the committed `benchmark.json` rather than replacing it silently.
