# Why full-board Grover is infeasible for 9×9 — and why QAOA runs on a sub-problem

Owner: Somnang (Quantum Algorithm Engineer)

This note justifies the two quantum designs in the project: **Grover's
Search on 4×4 (Easy)** and **QAOA on a reduced sub-problem for 9×9 (Hard)**.
It exists because a fair evaluation has to say what *cannot* be run, not
only what can.

---

## 1. Qubits needed to encode a 9×9 board

A cell holds one of nine digits, so it needs `log2(9) ≈ 3.17` bits. With
81 cells:

| Encoding | Qubits per cell | Total qubits |
| --- | --- | --- |
| Information-theoretic minimum (81 · log2 9) | ≈ 3.17 | **≈ 257** |
| Practical binary (4 bits per cell) | 4 | **324** |
| One-hot (9 bits per cell) | 9 | **729** |

The README's "≈ 290 qubits" is in the right ballpark for a binary
encoding plus oracle ancillas. The takeaway is the same in every scheme:
**a full 9×9 Grover circuit needs on the order of 10²–10³ qubits.**

For comparison, the 4×4 board uses 2 qubits per cell × 16 cells = 32 data
qubits, which Aer simulates easily.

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

Measured worst-case `grover.run()` time on Aer (statevector, data qubits for
empty cells only, givens hardwired into the oracle), 6 boards per row:

| Empty cells k | Search space N = 4^k | Qubits | Iterations | Worst time |
| --- | --- | --- | --- | --- |
| 2 | 16 | 7–8 | 3 | ≈ 0.2 s |
| 3 | 64 | 10–12 | 6 | ≈ 0.2 s |
| 4 | 256 | 15–16 | 12 | ≈ 3.9 s |
| 5 | 1024 | 19–23 | 25 | ≈ 57 s |

Grover searches **every** empty cell; nothing is solved classically. Five
blanks already reach the 60 s race timeout, so the Easy generator leaves at
most `EASY_MAX_BLANKS` = 4 blanks (12–13 clues). The cap exists only to keep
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

Measured at race settings (p = 1, 3 COBYLA restarts, 12-qubit budget) on 8
generated Hard puzzles: **6/8 boards solved**, mean 23.6 s, max 100 s,
about 27 QAOA steps and 7.9 attempts per board. The Rx mixer leaks
amplitude out of the one-hot subspace, which limits p = 1 QAOA. An XY mixer,
which keeps the state one-hot, is the planned improvement. This is
**genuine quantum optimization with no classical-speedup claim**.

## 5. One-line summary

> Full-board Grover for 9×9 needs ≈ 257–324 qubits and ≈ 10³⁸ iterations —
> physically impossible. We show real Grover where it fits (4×4) and
> iterative QAOA where it is the runnable choice (9×9, one small step at a time).
