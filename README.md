# QuSud Race – Human vs Classical vs Quantum

> A browser game where **three players race to solve the same Sudoku puzzle** — a human, an ML solver, and a quantum algorithm.

**Course:** Quantum Computing
**Group:** Gen10 G2 – Software Engineering
**Team Size:** 5

---

## What is QuSud Race?

QuSud Race is a browser game built around one question: **who solves a Sudoku fastest, and what does it cost them?**

The user picks a difficulty level and a fresh puzzle is generated automatically. A live three-way race then begins on the same board:

| Player              | Who / what it is                                                                  |
| ------------------- | --------------------------------------------------------------------------------- |
| **Human**     | You — solving the board manually with the mouse or keyboard                      |
| **Classical** | A machine-learning solver that infers the missing digits server-side              |
| **Quantum**   | A quantum algorithm (Grover's Search at Easy, QAOA at Hard) on a Qiskit simulator |

When every player finishes, the results screen compares all three on **time**, **correctness**, and **search/optimization cost** — the number of oracle queries or circuit evaluations each solver needed. That last metric is where quantum stands out.

> **There is no image upload.** The user only selects a difficulty level. The backend generates a unique puzzle for every session automatically.

---

## Quantum Algorithms

The project uses **two distinct quantum paradigms**, one per level, to show what quantum computing can do on a combinatorial problem.

### 🔵 Easy (4 × 4) — Grover's Search

Grover's algorithm is a **quantum search** technique. It finds the correct answer in ~√N steps instead of N — a provable quadratic speedup over brute-force search.

- Each cell is encoded as **2 qubits** (values 1–4 → 2-bit binary)
- The oracle checks all row, column, and box constraints simultaneously in superposition
- After ~√N Grover iterations, the correct board is amplified to a high measurement probability
- Grover searches **every empty cell** of the board; givens are fixed constants inside the oracle, and nothing is solved classically
- **Qubit count:** 2 per empty cell + one flag per blank and per pair of blanks that share a group, + 1 phase qubit (4–13 qubits for the 1–4 blanks the sweep measures; 11 qubits for the 3-blank Easy puzzle in the committed race) — simulated gate by gate on Qiskit Aer
- **Claim:** ✅ Real quadratic advantage in oracle calls (√N vs N)

### 🔴 Hard (9 × 9) — QAOA (Quantum Approximate Optimization Algorithm)

QAOA is a **quantum optimization** technique. It encodes the puzzle as a combinatorial optimization problem, builds a cost Hamiltonian that penalizes constraint violations, and uses a parameterized quantum circuit to find the minimum-cost solution.

- **Iterative QAOA fills the whole board** — no classical solver fills any cell. Each step takes a small group of empty cells (at most 12 one-hot qubits), runs QAOA on it, and commits the digits that every valid measured sample agrees on. Then it moves to the next group until the board is full.
- A COBYLA variational optimizer tunes the circuit angles to minimize violations at each step
- If a committed digit turns out wrong (some empty cell has no digit left), the board restarts from the givens. After the attempt or time cap, the player honestly reports `did_not_finish`, never a wrong board.
- **Qubit count:** ≤ 12 qubits per step (one-hot over each cell's candidates), about 27 steps per board — simulated on a NumPy statevector
- **Measured (committed benchmark, 3 Hard puzzles, seed 0):** 3/3 boards solved with iterative QAOA, mean 5.1 s, mean 4,546 circuit evaluations, 12 qubits per step. The transverse-field (Rx) mixer leaks amplitude out of valid one-hot states, which limits QAOA at p = 1. The XY mixer is the planned fix. (The "6 of 8" figure in `quantum/qaoa.py` comments is a tuning measurement, not a committed benchmark.)
- **Claim:** ⚠️ Genuine quantum optimization, but no classical speedup claim at this circuit depth

> **Why two algorithms?** Grover (search) and QAOA (optimization) are fundamentally different quantum strategies. Showing both makes the project stronger academically and demonstrates two real quantum paradigms.

> **Why not full-board Grover for 9 × 9?** Full 9 × 9 Grover needs ~324 qubits (4 bits per cell) and √(9⁸¹) iterations — far beyond any simulator or current hardware. Iterative QAOA, one small sub-problem at a time, is the honest, runnable alternative.

---

## Levels

| Level          | Grid   | Quantum Algorithm   | Paradigm             | Claim                                                   |
| -------------- | ------ | ------------------- | -------------------- | ------------------------------------------------------- |
| **Easy** | 4 × 4 | Grover's Search     | Quantum Search       | ✅ Quadratic speedup in oracle calls                    |
| **Hard** | 9 × 9 | Iterative QAOA (whole board) | Quantum Optimization | ⚠️ Genuine quantum optimization, no classical speedup |

---

## How a Game Session Works

```
1. User opens the game and selects Easy (4×4) or Hard (9×9)
        ↓
2. Backend generates a fresh random puzzle for this session
   (unique every time — no two games are the same)
        ↓
3. All three players start simultaneously on the same board:
   ├─ Human panel    — user solves it manually
   ├─ Classical panel — ML solver runs on the server
   └─ Quantum panel   — Grover (Easy) or QAOA (Hard) runs on the server
        ↓
4. Each player finishes → panel shows ✅ COMPLETE with time + stats
        ↓
5. Results screen: timer bars, correctness badges,
   and a search/optimization cost comparison chart
```

---

## How We Compare the Players

Each player is scored on three axes:

1. **Time to solve** — how long from start to finish.
2. **Correctness** — did it produce a valid, complete, unique solution?
3. **Search / optimization cost** — oracle queries (Grover), circuit evaluations (QAOA), or ML forward passes. This is the headline quantum metric.

All three appear side by side on the results screen, keeping the game both entertaining and scientifically honest.

> **Reading the race honestly.** The animated race fills boards at a watchable
> pace and the faster board is the solver that needed **fewer searches** — it is a
> visual of search efficiency, not wall-clock time. The real solver milliseconds
> are in the results table's **Compute time** column. Because the "quantum
> machine" is a classical simulator here, on Easy (4×4) the Grover circuit can
> take far *longer* in wall-clock than the classical solver even though it uses
> fewer oracle calls. The live race runs QAOA at reduced depth `p = 1`
> (`quantum/qaoa.py` `RACE_*`) to keep latency watchable; the research
> experiments use the deeper `p = 2` defaults. Neither is a hardware speed-up.

---

## Tech Stack

| Layer              | Technology                                             |
| ------------------ | ------------------------------------------------------ |
| Frontend           | React                                                  |
| Backend API        | FastAPI (Python)                                       |
| Real-time Race     | WebSocket                                              |
| Puzzle Generation  | On-demand procedural generator (Python)                |
| Classical Player   | Python ML solver (constraint-propagation-guided model) |
| Quantum Circuit    | Qiskit                                                 |
| Quantum Simulation | Qiskit Aer                                             |
| QAOA Optimizer     | COBYLA (via Qiskit)                                    |
| Noisy Simulation   | FakeKolkata                                            |
| Error Mitigation   | Mitiq                                                  |
| Version Control    | GitHub                                                 |
| Deployment         | Docker Compose + Coolify (see `docs/deployment.md`)      |

---

## Deploying

Two shapes are supported; pick one.

**Single container (simplest for Coolify).** The root `Dockerfile` builds the
React app into the FastAPI image, so one process serves the page and the API on
port 9333. One app, one domain, nothing to proxy.

```bash
docker build -t qusud-race .
docker run -p 9333:9333 qusud-race     # http://localhost:9333
```

**Two containers (nginx + backend).** Same origin, nginx in front with long
asset caching. Use `docker-compose.yaml`.

```bash
# Production shape (Coolify sets the domain and terminates TLS):
docker compose up -d --build

# Locally, to get a published port on http://localhost:8080:
docker compose -f docker-compose.yaml -f compose.local.yaml up -d --build
docker compose -f docker-compose.yaml -f compose.local.yaml down
```

The full Coolify walkthrough — creating the resource, setting the domain,
environment variables, first-deploy verification, and rollback — is in
[`docs/deployment.md`](docs/deployment.md).

> Both shapes run **one backend replica by design**: game sessions and the warm
> quantum worker live in process memory.

---

## Team Roles & Responsibilities

Each member owns one primary module **and** one quantum coding task — everyone touches both the technical build and the quantum science.

---

### 👤 Somnang — Quantum Algorithm Engineer

**Primary:** Grover's Search (Easy) + QAOA ansatz & optimizer (Hard)
**Quantum task:** Build both circuit cores — Grover oracle and QAOA ansatz

**Grover — Easy 4 × 4**

- [x] Implement Grover's Search on Qiskit (`quantum/grover.py`)
- [x] Build the oracle enforcing row, column, and box constraints in superposition
- [x] Build the Grover diffusion operator; set the correct iteration count (~√N)
- [x] Verify the circuit finds the correct solution across random Easy puzzles
- [x] Return: `{ solution, oracle_calls, qubits, circuit_depth, shots }`

**QAOA — Hard 9 × 9 (ansatz + optimizer)**

- [x] Build the QAOA ansatz circuit (`quantum/qaoa.py`) — parameterized Rz/Rx layers, start at depth p = 1
- [x] Run COBYLA to minimize the cost function; tune to p = 2 if needed
- [x] Decode the lowest-cost bitstring back into Sudoku digit assignments
- [x] Return: `{ solution, circuit_evaluations, qubits, circuit_depth, approximation_ratio }`
- [x] Document clearly why full-board Grover is infeasible for 9 × 9
- [ ] Walk every teammate through both circuits at least once

---

### 👤 Rayu — Quantum Experiments & Benchmarking

**Primary:** Benchmark harness + noise experiments
**Quantum task:** Build the QAOA cost Hamiltonian and run all noise experiments

**QAOA — Hard 9 × 9 (Hamiltonian)**

- [x] Formulate the sub-problem as a cost Hamiltonian penalizing constraint violations (`quantum/qaoa_hamiltonian.py` — shared with Somnang)
- [x] Verify the Hamiltonian scores valid boards lower than invalid ones before Somnang plugs in the ansatz (`quantum/verify_hamiltonian.py`, exhaustive over all 2ⁿ states)

**Benchmarking & Experiments**

- [x] Build the benchmark harness: capture time, correctness, and search/optimization cost for all three players (`benchmarks/harness.py`)
- [x] Compute the Grover search-cost comparison (√N vs N) and format it for the results screen (`benchmarks/cost.py` → `GET /game/{id}/comparison`)
- [x] Compute the QAOA approximation ratio vs classical solver for Hard results (`benchmarks/cost.py`)
- [x] Run **Experiment 1 – Ideal**: Qiskit Aer statevector, no noise — baseline for both algorithms (`quantum/experiments/ideal.py`)
- [x] Run **Experiment 2 – Noisy**: FakeKolkata — record degradation in solution quality (`quantum/experiments/noisy.py`)
- [x] Run **Experiment 3 – Mitigated**: Mitiq zero-noise extrapolation — measure recovery (`quantum/experiments/mitigated.py`)
- [x] Produce the **scaling figure**: oracle calls / QAOA evaluations vs problem size (4×4 → 9×9 → 16×16) with hardware-limit line (`quantum/experiments/scaling.py` → `docs/figures/scaling.svg`)
- [x] Run the **speed study**: human (cited) vs four classical solvers vs Grover on the same boards, with the computed crossover where Grover's √N overtakes brute force's N (`benchmarks/speed.py` → `benchmarks/reports/speed.json`, `docs/figures/speed-*.png`)

---

### 👤 Nike — Classical AI Player & Puzzle Generator

**Primary:** ML solver + on-demand puzzle generator
**Quantum task:** Build the board-to-qubit encoder that both Grover and QAOA depend on

**Quantum encoder**
- [x] Implement `quantum/encoder.py`: convert a puzzle's empty cells into the 2-qubit-per-cell initialization format Grover's oracle expects.
- [ ] Extend the encoder to produce the variable list the QAOA Hamiltonian uses for Hard puzzles (QAOA builds its variable list internally in `quantum/qaoa.py`)
- [x] Verify the encoding round-trips correctly: encode → decode gives back the original board

**Classical player & puzzle generator**
- [x] Build the on-demand puzzle generator (`backend/puzzle_generator/generator.py`): given a difficulty, procedurally produce a valid, uniquely-solvable board — fresh every session
- [x] Confirm every generated puzzle has exactly one solution (`backend/puzzle_generator/validator.py`)
- [x] Expose `generate_puzzle(difficulty) → { givens, solution }` as the interface the backend calls
- [x] Build the classical ML solver (`backend/classical_ml/model.py`) — a trained model, not a plain backtracker
- [x] Wrap it with a constraint checker (`backend/classical_ml/constraint_check.py`) so outputs are always valid Sudoku
- [x] Return: `{ solution, checks_used, time }`

The backend modules use `easy` for 4×4 and `hard` for 9×9. Call `generate_puzzle(level)` for a fresh puzzle; the `solution` is for backend use and should not be sent to the browser. Call `backend.classical_ml.solve(givens)` to get the solution and solver statistics. Its locally trained linear ranker guides the search, while the constraint checker guarantees the returned board obeys Sudoku rules. The `POST /game` endpoint returns only `{"board": givens}` and is wired to the frontend's level selection. Start the API from the repository root with `uvicorn backend.main:app --reload` after installing `backend/requirements.txt`.

---

### 👤 Taingchay — Backend API Developer

**Primary:** FastAPI backend + race orchestration
**Quantum task:** Wire Qiskit circuit execution inside FastAPI and parse quantum measurement results

**Quantum integration**

- [x] In `backend/game_engine.py`, call `grover.run()` and `qaoa.run()` as async tasks and collect their result objects
- [x] Parse raw Qiskit measurement counts: extract the most-frequent bitstring, convert to digit assignments, attach qubit and depth metadata
- [x] Handle quantum timeouts: return `{ status: "did_not_finish", reason: "timeout" }` without crashing the race

**Backend API**

- [x] Build the FastAPI server with these endpoints:
  - `GET /levels` — list Easy / Hard with grid size and quantum algorithm used
  - `POST /game` — call the puzzle generator, create a session, return the fresh board
  - `POST /game/{id}/solve` — run Classical and Quantum solvers in parallel, return results
  - `POST /game/{id}/submit` — receive and validate the human's completed board
  - `GET /game/{id}/results` — return the three-way comparison data
- [x] Add WebSocket live updates so panels show real-time solver progress
- [x] Implement the fair race timer: all three clocks start at the same instant
- [x] Route Hard → QAOA and Easy → Grover at the API layer; enforce it so it cannot be bypassed
- [x] Ensure `POST /game` always calls the puzzle generator fresh — never reuse a previous session's board

---

### 👤 Reach — Frontend Developer & Project Integrator

**Primary:** React game UI + full integration
**Quantum task:** Build the quantum visualizations — Grover measurement histogram and QAOA cost landscape

**Quantum visualizations**

- [x] Render a **Grover measurement histogram** in the Quantum panel: bar chart of bitstring → probability (Easy sessions)
- [x] Render a **QAOA cost landscape** in the Quantum panel: line chart of cost value per optimizer iteration (Hard sessions)
- [x] Label each chart correctly — "ideal", "noisy", or "mitigated"

**Game UI**

- [x] Build the **level-select screen** (Easy 4×4 / Hard 9×9) — the first and only screen before the race
- [x] Show a **"Generating puzzle…"** spinner while the backend builds the fresh board
- [x] Build the three-panel race view:
  - Human panel — interactive grid, number entry, conflict highlighting
  - Classical panel — solver status, checks used, running timer
  - Quantum panel — qubit count, oracle calls (Grover) or circuit evaluations (QAOA), plus visualizations
- [x] Show **✅ COMPLETE** on each panel the moment that player finishes
- [x] Build the results screen: timer bars, correctness badges, search/optimization cost chart
- [x] Show the correct quantum label per level:
  - Easy → *"Grover's Search — quadratic speedup in oracle calls (√N vs N)"*
  - Hard → *"QAOA — quantum optimization, one group of cells at a time"*
- [x] Integrate with the backend over REST + WebSocket (coordinate with Taingchay) — `frontend/src/api/client.js` `watchRace()` consumes `WS /ws/{id}`
- [x] Run final integration testing across all five modules (`tests/test_integration.py` — real Grover/QAOA, no mocks; run `python -m pytest tests -q` from the repo root)
- [x] Manage the GitHub repo: branch strategy, pull requests, merge conflicts

---

## Task Balance Summary

| Member    | Primary module                           | Quantum task                                        | Tasks |
| --------- | ---------------------------------------- | --------------------------------------------------- | ----- |
| Somnang   | Grover circuit + QAOA ansatz & optimizer | Grover oracle + QAOA ansatz layers                  | 9     |
| Rayu      | Benchmark harness + experiments          | QAOA cost Hamiltonian + all noise experiments       | 9     |
| Nike      | ML solver + puzzle generator             | Board-to-qubit encoder (`encoder.py`)             | 9     |
| Taingchay | FastAPI backend + race orchestration     | Qiskit wiring in FastAPI + parse measurement counts | 9     |
| Reach     | React UI + integration                   | Grover histogram + QAOA cost landscape charts       | 10    |

---

## Quantum Practice — All Members

Every member completes this shared ladder independently before the project is submitted.

| Step | Task                                                                                            |
| ---- | ----------------------------------------------------------------------------------------------- |
| 1    | Run the ideal Grover circuit for a fixed 4×4 puzzle; read and interpret the solution bitstring |
| 2    | Run the QAOA circuit for a 4-cell sub-problem; read the lowest-cost bitstring                   |
| 3    | Add FakeKolkata noise to both circuits; compare solution quality before and after               |
| 4    | Apply Mitiq zero-noise extrapolation; record how much quality is recovered                      |
| 5    | Change one given cell to an invalid value; confirm both circuits reject the board               |
| 6    | Record qubit count, circuit depth, and shots / evaluations for each run                         |

---

## Experiments

| Experiment     | Setup                                     | Covers        | Goal                                                  |
| -------------- | ----------------------------------------- | ------------- | ----------------------------------------------------- |
| 1 – Ideal     | Qiskit Aer, no noise                      | Grover + QAOA | Establish correct baselines for both algorithms       |
| 2 – Noisy     | FakeKolkata noise model                   | Grover + QAOA | Measure how noise degrades each algorithm             |
| 3 – Mitigated | Mitiq zero-noise extrapolation            | Grover + QAOA | Measure how much mitigation recovers                  |
| 4 – Scaling   | Oracle calls / QAOA evals vs problem size | Both          | Show where quantum advantage survives hardware limits |
| 5 – Speed     | Human vs classical vs quantum wall clock  | Both          | Measure who actually finishes first, and where the crossover is |

---

## Project Timeline

| Week   | Focus                                              | Owner(s)         |
| ------ | -------------------------------------------------- | ---------------- |
| Week 1 | Grover oracle + circuit for 4×4                   | Somnang          |
| Week 1 | Board-to-qubit encoder                             | Nike             |
| Week 1 | Repo structure + level-select UI shell             | Reach, Taingchay |
| Week 2 | QAOA cost Hamiltonian                              | Rayu             |
| Week 2 | QAOA ansatz + optimizer                            | Somnang          |
| Week 2 | Puzzle generator + ML solver                       | Nike             |
| Week 2 | Race API, WebSocket, timers, Qiskit wiring         | Taingchay        |
| Week 2 | Benchmark harness + Grover ideal/noisy experiments | Rayu             |
| Week 3 | QAOA experiments + scaling figure                  | Rayu             |
| Week 3 | Three-panel race UI + quantum visualizations       | Reach            |
| Week 3 | Results screen                                     | Reach            |
| Week 3 | Quantum practice ladder — all members             | All              |
| Week 3 | Full integration testing                           | All              |
| Week 3 | Final report + presentation                        | All              |

---

## Repository Structure

```
QuSud/
├── frontend/                   # React game UI (Reach)
│   └── src/
│       ├── pages/              # LevelSelect, RaceView, Results
│       └── components/         # HumanGrid, SolverPanel, GroverChart, QAOAChart, RaceChart
├── backend/                    # FastAPI server (Taingchay)
│   ├── main.py
│   ├── routes/
│   └── game_engine.py          # session state, race timer, Qiskit wiring, orchestration
├── quantum/                    # Quantum algorithms (Somnang + Rayu + Nike)
│   ├── grover.py               # Grover solver — Easy 4×4           (Somnang)
│   ├── qaoa.py                 # QAOA solver — Hard 9×9, iterative (Somnang + Rayu)
│   ├── qaoa_hamiltonian.py     # cost Hamiltonian, scoring + Pauli form (Rayu)
│   ├── encoder.py              # board → qubit / Hamiltonian encoding (Nike)
│   ├── verify_hamiltonian.py   # exhaustive proof the Hamiltonian is exact (Rayu)
│   └── experiments/            # Noise experiments                   (Rayu)
│       ├── noise.py            # FakeKolkata calibration → Aer noise model
│       ├── ideal.py            # Experiment 1 — ideal baseline
│       ├── noisy.py            # Experiment 2 — noisy degradation
│       ├── mitigated.py        # Experiment 3 — Mitiq ZNE recovery
│       ├── scaling.py          # scaling figure + hardware limit
│       └── run_all.py          # runs all four, writes docs/experiments.md
├── classical_ml/               # Classical player (Nike)
│   ├── model.py
│   └── constraint_check.py
├── puzzle_generator/           # On-demand puzzle generation (Nike)
│   ├── generator.py            # generate_puzzle(difficulty) → { givens, solution }
│   └── validator.py            # confirm unique solution
├── benchmarks/                 # Comparison harness (Rayu)
│   ├── harness.py              # three players on fresh puzzles → JSON report
│   ├── cost.py                 # √N-vs-N and approximation-ratio payloads
│   ├── speed.py                # speed study: human vs classical vs quantum → speed.json
│   └── speed_figures.py        # draws the three speed-*.png figures
├── docs/                       # api-contract, experiments.md, figures/
├── README.md
└── requirements.txt
```

---

## Deliverables

1. **Playable Web Game** — two levels, three racing players, complete results screen, fresh puzzle every session
2. **Quantum Solver** — Grover's Search for the whole 4×4, iterative QAOA for the whole 9×9
3. **Classical ML Player** — trained solver with constraint checking
4. **On-Demand Puzzle Generator** — unique valid puzzle produced per session
5. **Source Code** — full codebase on GitHub
6. **Experimental Results** — ideal / noisy / mitigated runs for both algorithms, plus the scaling analysis
7. **Final Report & Presentation** — documentation and live demo

---

## Getting Started

### 1. Clone the repository

```bash
git clone <repository-url>
cd QuSud
```

### 2. Install Python dependencies

Run on **Python 3.12** (Mitiq 1.1.0 supports 3.11–3.12 only, and it pins NumPy
below 2.5 — see the comments in `backend/requirements.txt`). A virtual environment
keeps this self-contained:

```bash
python3.12 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -U pip setuptools wheel
pip install -r backend/requirements.txt
```

Sanity-check that every experiment loads (this confirms Mitiq and
`qiskit-ibm-runtime` resolved correctly):

```bash
for m in ideal noise noisy mitigated scaling; do
  python -c "import quantum.experiments.$m; print('$m OK')"
done
```

### 3. Install frontend dependencies

```bash
cd frontend
npm install
```

### 4. Run the backend (from the repository root)

```bash
uvicorn backend.main:app --reload
```

### 5. Run the frontend

```bash
cd frontend
npm start
```

The frontend only draws the game; puzzles, solvers and scoring all run in the Python backend at `http://localhost:8000`. Start the backend first, otherwise the game shows "The game server did not respond".

---

## Authors

| Name      | Role                                    |
| --------- | --------------------------------------- |
| Somnang   | Quantum Algorithm Engineer              |
| Rayu      | Quantum Experiments & Benchmarking      |
| Nike      | Classical AI Player & Puzzle Generator  |
| Taingchay | Backend API Developer                   |
| Reach     | Frontend Developer & Project Integrator |
