# Generated quantum circuit figures

Successful quantum solves save PNG circuit diagrams in separate folders:

- `figures/grover_circuite/` stores one Grover diagram per puzzle.
- `figures/qaoa_circuite/` stores one QAOA diagram for each step in the
  successful attempt.

Filenames include a stable fingerprint of the original puzzle, so solving the
same board again reuses its existing figure. QAOA filenames also include the
step number.
