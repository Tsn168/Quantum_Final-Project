# Why full-board Grover is infeasible for 9×9 — and why QAOA runs iteratively

Owner: Somnang (Quantum Algorithm Engineer)

This note justifies the two quantum designs in the project: **Grover's
Search on the whole 4×4 board (Easy, every empty cell searched)** and
**iterative QAOA over the whole 9×9 board (Hard, one small sub-problem per
step)**. It exists because a fair evaluation has to say what *cannot* be run,
not only what can.

---

## 1. Qubits needed to encode a 9×9 board

A cell holds one of nine digits, so it needs `log2(9) ≈ 3.17` bits. With
81 cells:

| Encoding | Qubits per cell | Total qubits |
| --- | --- | --- |
| Information-theoretic minimum (81 · log2 9) | ≈ 3.17 | **≈ 257** |
| Practical binary (4 bits per cell) | 4 | **324** |
| One-hot (9 bits per cell) | 9 | **729** |

The README quotes the practical binary figure, **324 qubits** (4 bits per
cell). The takeaway is the same in every scheme: **a full 9×9 Grover circuit
needs on the order of 10²–10³ qubits.**

For comparison, the 4×4 board uses 2 qubits per cell × 16 cells = 32 data
qubits, which Aer simulates easily. The live circuit is smaller still: only
the empty cells get data qubits, so a board with k blanks costs 2k data qubits
plus one flag per constrained blank, one flag per same-group blank pair and one
phase qubit — **4, 7, 10 and 13 qubits for k = 1..4**. The size crosses Aer's
63-qubit limit at k = 12, with 69 qubits.

## 2. Iterations needed

Grover needs `≈ (π/4)·√N` iterations, where `N` is the number of states
in the search space. With 81 independent cells:

```
N  = 9^81 ≈ 1.96 × 10^77
√N ≈ 4.4 × 10^38   oracle iterations
```

Even at an optimistic 1 ns per iteration that is `≈ 4 × 10^29 s`, about
**10¹² times the age of the universe**. Grover's quadratic speedup is
real, but it is a polynomial factor against an exponential wall — it does
not make an exponential search space tractable.

## 3. Why a simulator cannot help either

A statevector simulator stores `2^n` complex amplitudes. At `n = 324`
that is `2^324 ≈ 10^97` amplitudes — more than the number of atoms in the
observable universe. No classical machine can hold it. So the limit is
not "our laptop is slow"; it is a hard memory wall.

## 4. What we do instead

### Easy — 4×4, real Grover

Full search over the empty cells. The search space is `N = 4^k` for `k`
empty cells, so `√N = 2^k` iterations — genuinely cheap.

Measured with `grover.run()` on Aer (statevector, data qubits for empty cells
only, givens hardwired into the oracle; one circuit per size, 1024 shots):

| Empty cells k | Search space N = 4^k | Qubits | Iterations | Circuit depth | Ideal time |
| --- | --- | --- | --- | --- | --- |
| 1 | 4 | 4 | 1 | 24 | ≈ 0.15 s |
| 2 | 16 | 7 | 3 | 69 | ≈ 0.10 s |
| 3 | 64 | 10 | 6 | 146 | ≈ 0.21 s |
| 4 | 256 | 13 | 12 | 290 | ≈ 0.66 s |
| 6 | 4,096 | 24 | 50 | 2,953 | built, not simulated |
| 8 | 65,536 | 39 | 201 | 21,912 | built, not simulated |
| 12 | 16,777,216 | 69 | 3,216 | 517,779 | built, above the 63-qubit cap |

Grover searches **every** empty cell; nothing is solved classically. The
ideal simulator stops after k = 4 (deeper circuits do not finish on a laptop),
noisy sampling stops after k = 3 (k = 3 takes about 20 s), and zero-noise
extrapolation stops after k = 2. The Easy generator leaves at most
`EASY_MAX_BLANKS` = 4 blanks (12–13 clues), so the live race never exceeds
13 qubits; the largest measured Easy race had 3 blanks (11 qubits, 6 oracle
calls) and the 4-blank sweep point is 13 qubits. The cap exists only to keep
the gate-level simulation fast, not because the circuit could not be built.

### Hard — 9×9, iterative QAOA over the whole board

Instead of searching `9^81` states in one circuit, the Hard level runs QAOA
many times on small pieces, and **every empty cell gets its digit from a QAOA
measurement**. No classical solver fills any cell.

1. Pick the next step's cells (`select_step_cells`): cells with one candidate
   first; otherwise a whole row / column / box that fits the budget, plus the
   most constrained cells coupled to it, up to 12 one-hot qubits.
2. Encode each cell **one-hot over its candidates** (m candidates → m qubits)
   and build the cost Hamiltonian (`qaoa_hamiltonian.py`).
3. Run COBYLA over the QAOA angles, measure 1024 shots, and commit the cells
   whose digit agrees across every feasible (zero-cost) measured sample.
4. Repeat until the board is full. If a commit was wrong (an empty cell is
   left with no candidates), restart from the givens. After the attempt or
   time cap the player reports `did_not_finish`, never a wrong board.

The committed benchmark (`benchmarks/reports/benchmark.json`, 3 Hard puzzles,
seed 0) reports **3/3 Hard boards correct** with iterative QAOA, a mean of
5.1 s per board, 4,546 circuit evaluations and 12 qubits per step. A tuning
measurement kept in the comments of `quantum/qaoa.py` (not in any committed
benchmark file) recorded 6/8 on 8 generated Hard puzzles at race settings
(p = 1, 3 COBYLA restarts, 12-qubit budget): mean 23.6 s, max 100 s, about 27
QAOA steps and 7.9 attempts per board. The Rx mixer leaks amplitude out of the
one-hot subspace, which limits p = 1 QAOA; an XY mixer, which keeps the state
one-hot, is the planned improvement. This is **genuine quantum optimization
with no classical-speedup claim**.

## 5. One-line summary

> Full-board Grover for 9×9 needs ≈ 324 qubits and ≈ 10³⁸ iterations —
> physically impossible. We show real Grover where it fits (the whole 4×4
> board, every empty cell) and iterative QAOA where it is the runnable choice
> (9×9, one small step at a time, every digit from a QAOA measurement).
