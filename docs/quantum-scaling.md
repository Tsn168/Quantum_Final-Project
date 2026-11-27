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

Measured runtimes on Aer (matrix-product-state method):

| Empty cells | Search space N | Data+ancilla qubits | Wall time | Success |
| --- | --- | --- | --- | --- |
| 2 | 16 | 50 | ≈ 0.1 s | ≈ 96–100 % |
| 4 | 256 | 63 | ≈ 3 s | ≈ 98 % |
| 5 | 1024 | 68 | ≈ 17 s | ≈ 99.9 % |

Because a real Easy puzzle has 6–9 blanks, `grover.run()` caps the quantum
search at `max_cells` (default 4) empty cells and completes the remaining
cells classically. The Grover circuit still decides its sub-problem from
the givens alone, so the result is an honest quantum sub-solve, not a
disguised backtracker. Raise `max_cells` if you can afford the runtime.

### Hard — 9×9, QAOA on a sub-problem

Instead of searching `9^81` states, the Hard level:

1. Picks a single row / column / box with 2–4 empty cells, choosing the
   most constrained one so the sub-problem is genuinely ambiguous.
2. Encodes each sub-cell **one-hot over its candidates** (m candidates →
   m qubits), so a 3-cell sub-problem is typically only ~5–8 qubits —
   comfortably simulable.
3. Runs COBYLA over the QAOA angles; the lowest-cost feasible bitstring is
   QAOA's committed value for those cells.
4. A classical solver completes the remaining cells. If QAOA's chosen
   values admit no completion, the player reports `did_not_finish` — the
   quantum guess was simply wrong.

This is the honest alternative: **genuine quantum optimization, on a
problem small enough to run**, with no classical-speedup claim at this
circuit depth (see README). In practice the sub-problem solver succeeds
on ~90–100 % of generated Hard puzzles at p = 2 (`quantum/verify_qaoa.py`).

## 5. One-line summary

> Full-board Grover for 9×9 needs ≈ 257–324 qubits and ≈ 10³⁸ iterations —
> physically impossible. We show real Grover where it fits (4×4) and
> QAOA where it is the runnable choice (9×9 sub-problem).
