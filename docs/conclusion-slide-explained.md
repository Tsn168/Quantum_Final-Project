# Conclusion slide — full explanation

A walkthrough of every claim on the QuSud conclusion slide: what it means, where
the number comes from, and where the slide and the repository disagree.

Owner: Rayu (Quantum Experiments & Benchmarking).

---

## The headline

> Quantum search really needs **fewer searches** (12 vs 256 on Easy), but qubits
> and noise still limit it today.

**What "12 vs 256" means.** Easy puzzles in this project have four empty cells.
Each cell holds a 4-way choice, so there are 4⁴ = **256 possible boards**. A
brute-force search tries all of them. Grover's algorithm needs about
(π/4)·√256 = **12 oracle calls**. On the metric the project set out to measure —
how many candidates you must inspect — quantum search is **21.3× better**.

**Where it comes from.** `docs/figures/scaling.csv`, the `grover` rows:

| k (empty cells) | search space | brute force | Grover calls | speed-up | qubits |
| --- | --- | --- | --- | --- | --- |
| 4 | 256 | 256 | **12** | 21.3× | 51 |
| 8 | 65,536 | 65,536 | 201 | 326× | 67 |

**What "but" means.** Fewer searches does not mean *faster*, and it does not mean
*bigger puzzles*. Those same four cells cost a **51-qubit** circuit, and on a
noisy device the answer collapses from 1.00 to 0.15 correct. The advantage is
real but narrow: won on one axis, cancelled on two others. That is exactly why
the project compares three axes instead of only timing.

**Note on the live game.** In an actual race the game caps Grover at 3 empty
cells (`backend/game_engine.py:44`, `QUSUD_GROVER_MAX_BLANKS`), so races show
**6 vs 64** rather than 12 vs 256. Same ratio (10.7×), smaller board. Both
numbers are correct; they are just different values of k.

---

## Challenges — what broke, and what fixed it

### Qubit wall

**Claim:** 4 empty cells needed 65 qubits (simulator max 63). Fix: qubits only
for empty cells.

**What happened.** Each empty 4×4 cell costs 2 data qubits. On top of that the
oracle needs ancilla qubits to hold the result of every "are these two cells
equal?" comparison, plus a phase qubit. Four cells came to **65 qubits** — past
Aer's matrix-product-state cap of **63**. Measured sizes:

| empty cells | qubits | depth |
| --- | --- | --- |
| 1 | 44 | 201 |
| 2 | 51 | 1,188 |
| 3 | 58 | 3,549 |
| 4 | **65** | 9,447 |

**Why the fix works.** Only the empty cells go into superposition; the given
digits are set with X gates and never searched. The remaining empty cells are
filled by the classical solver first (`sudoku_utils.select_sub_cells` then
`merge_with_classical`), and Grover searches only the chosen few. The circuit
therefore stays under the cap while still doing a genuine quantum search on part
of the board. It is a real compromise, not a workaround: the quantum player
decides fewer cells than the puzzle has.

**Honest framing for the slide.** The wall is made of qubits, not seconds. The
project did not run out of time; it ran out of qubits.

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
3–4 cells in one row, column or box. Something has to fill the rest of the 9×9
board. If that something is a full classical solver, then a "QAOA win" is really
a classical win wearing a quantum hat, and the comparison is meaningless.

**The honest design.** QAOA proposes values for its chosen cells; a classical
completer only finishes the *remaining* cells and then checks the board against
the rules. The quantum player is responsible for the decisions it actually makes,
and the report says so rather than letting the classical solver carry it.

---

## Limitations — the negatives, stated plainly

### "Only tested on a simulator with FakeKolkata noise, which cut Grover's accuracy from 1.00 to 0.15"

**Correct, and it is the most important limitation on the slide.**

The noise model is not invented: `quantum/experiments/noise.py` reads the real
FakeKolkata calibration at run time — 1-qubit error 3.2×10⁻⁴, 2-qubit error
1.1×10⁻², readout 1.2 %, T1 121 µs, T2 29 µs — and applies it as depolarizing
plus readout error.

| | ideal | noisy (FakeKolkata) |
| --- | --- | --- |
| Grover P(correct board) | **1.000** | **0.147** |
| distinct bitstrings returned | 1 | 369 |
| Mitiq ZNE estimate | — | 0.198 |

Two details worth being able to defend:

- **The top bitstring is still correct.** The probability collapses, but the
  most frequent outcome still decodes to the right board. That is why the game's
  "take the most frequent shot" strategy keeps working even at 0.147.
- **Mitigation barely helps.** Zero-noise extrapolation recovers
  (0.198 − 0.147)/(1.000 − 0.147) ≈ **5 %** of the lost accuracy. At this depth,
  noise is the dominant signal rather than a small perturbation to subtract.

**Caveat about the exact number.** The slide says 0.15. `docs/experiments.json`
records **0.147** (the experiment suite, seed 23). The later size sweep in
`docs/figures/grover-sweep.json` records **0.157** (different seed, same
conclusion). Quote whichever file you are showing; do not mix them.

### "QAOA solved only 6 of 8 Hard boards"

**This one cannot be verified from the repository as it stands.**

The committed benchmark — `benchmarks/reports/benchmark.json`, dated Nov 30 and
unmodified since — contains **3** Hard boards, and QAOA solved **2 of 3**
(`correct_rate: 0.667`). The two-thirds *rate* matches the slide; the *counts*
do not. No file in the repo records an 8-board run.

| | committed benchmark | slide |
| --- | --- | --- |
| Hard boards | 3 | 8 |
| QAOA correct | 2 | 6 |
| rate | 66.7 % | 75 % |

**What to do.** Either re-run `python -m benchmarks.harness --hard 8` so a file
backs the number, or soften the slide to "2 of 3". An examiner who opens
`benchmark.json` will see three.

### "Its Rx mixer drifts out of valid digits, so 2 boards ended as *did not finish*"

**The mechanism is real and correctly described; the count is not in the repo.**

QAOA uses a **one-hot encoding**: to say "this cell holds the digit 5", exactly
one qubit in that cell's group is set to `|1⟩` and the rest to `|0⟩`. The allowed
states are therefore `100`, `010`, `001` — one and only one.

The mixer is supposed to explore candidate assignments. An **Rx rotation**
rotates each qubit independently, which does **not** preserve the one-hot
property: probability leaks onto `000` (no digit chosen) and `110` (two digits
chosen at once). Those are invalid Sudoku assignments, so the optimizer spends
its effort on states that cannot be a solution, and the returned values may not
be usable digits at all. When the selected values cannot be placed into the
board, the classical completer fails and the player is marked `did_not_finish`.

**The stated fix is the correct one.** An **XY mixer** rotates probability
*within* each cell's group in a way that conserves Hamming weight, so the walk
stays inside the valid one-hot subspace. This is the standard fix in the QAOA
literature, and of everything on the slide it targets the actual defect rather
than a symptom.

**On the count.** The committed run has 1 did-not-finish out of 3, not 2 out of 8.
Same failure mode, different sample.

### "Easy is tiny: at most 4 empty cells (256 boards), so the classical solver still wins on time"

**True, and the fairest sentence on the slide.**

| | Easy mean time | Hard mean time |
| --- | --- | --- |
| Classical solver | **0.47 ms** | 95 ms |
| Quantum (simulated) | 1,667 ms | 224 ms |

The quantum player loses the stopwatch by three orders of magnitude — because
its qubits are *simulated on the same CPU* as everything else. This is why the
project compares `search_cost` (how many candidates each solver had to inspect)
as the headline metric, and shows wall-clock time beside it as an honest note
rather than as a result.

---

## Future work — what to do next

### "Run Grover on a real IBM chip with qiskit-ibm-runtime and compare with FakeKolkata"

**Right direction, with two practical warnings.**

The 44-qubit k=1 circuit does not fit a 27-qubit device, so the first real-hardware
run has to search **fewer cells** or be transpiled to a larger chip. Expect the
real result to be **worse** than FakeKolkata, not better: FakeKolkata is a static
calibration snapshot, while a live device drifts between calibration and job
execution, and queue time adds decoherence. The comparison is still worth making —
just aim it at "how close is the model?", not "does hardware help?".

### "Swap the Rx mixer for an XY mixer, so QAOA keeps valid digits and solves more Hard boards"

**The strongest item on the slide.** It names a specific defect, a specific fix,
and a testable outcome. If one change is made before the next presentation, make
this one — it converts a limitation into a before/after result.

### "Save every race result, so we compare players over many games, not one round"

**Correct, and it fixes the counting problem above.** The 3-vs-8 discrepancy
exists precisely because results are not persisted across rounds. Storing every
race would let the two-thirds success rate be stated with a sample size behind
it, and would let the search-cost comparison rest on more than three puzzles.

---

## Summary table — claim, verdict, evidence

| Slide claim | Verdict | Evidence |
| --- | --- | --- |
| 12 vs 256 searches on Easy | ✅ measured | `scaling.csv`, k=4 row |
| 4 cells needed 65 qubits, cap 63 | ✅ measured | `grover-sweep.json` |
| One circuit froze the server | ✅ design fact | `game_engine.py` subprocess + timeout |
| Noise cut Grover 1.00 → 0.15 | ✅ measured | `experiments.json` (0.147) |
| ZNE recovers only a few percent | ✅ measured | 5 % of the gap, `experiments.json` |
| QAOA solved 6 of 8 Hard boards | ⚠️ unverified | repo records 2 of 3 |
| 2 boards ended did-not-finish | ⚠️ unverified | repo records 1 of 3 |
| Rx mixer drifts out of valid digits | ✅ mechanism correct | one-hot encoding vs. independent rotation |
| Classical solver wins on time | ✅ measured | 0.47 ms vs 1,667 ms |
| Easy has at most 4 empty cells | ✅ measured | game cap at 3 blanks searched |

---

## If you want to back the unverified claims

From the repository root:

```bash
# 8 Hard boards so the "6 of 8" claim has a file behind it
.venv/bin/python -m benchmarks.harness --skip-easy --hard 8 \
    --out benchmarks/reports/benchmark-hard8.json
```

Then quote `benchmark-hard8.json` on the slide, or replace "6 of 8" and "2 boards"
with the counts that file reports.
