"""Final integration test — all five modules together, nothing mocked.

Owner: Reach (frontend & project integrator).

Plays one real game per level through the FastAPI app exactly the way the
React frontend does (frontend/src/api/client.js):

    puzzle generator (Nike) -> POST /game
    classical ML solver (Nike) + Grover / QAOA on Qiskit Aer (Somnang, Rayu)
        -> POST /game/{id}/solve, with live WS /ws/{id} events (Taingchay)
    human submit -> results -> cost comparison (benchmarks/cost.py, Rayu)

and checks every field the frontend pages read. Run from the repository root:

    python -m pytest tests -q
"""

import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app, engine

ROOT = Path(__file__).resolve().parents[1]
CLIENT_JS = ROOT / "frontend" / "src" / "api" / "client.js"

LEVELS = {"easy": (4, (2, 2), "grover", "oracle_calls"),
          "hard": (9, (3, 3), "qaoa", "circuit_evaluations")}


def is_valid_solution(board, givens, size, box):
    """A full, rule-abiding board that keeps every given digit."""
    digits = set(range(1, size + 1))
    if len(board) != size or any(len(row) != size for row in board):
        return False
    if any(set(row) != digits for row in board):
        return False
    if any({board[r][c] for r in range(size)} != digits for c in range(size)):
        return False
    br, bc = box
    for r0 in range(0, size, br):
        for c0 in range(0, size, bc):
            if {board[r][c] for r in range(r0, r0 + br) for c in range(c0, c0 + bc)} != digits:
                return False
    return all(g == 0 or g == board[r][c]
               for r, row in enumerate(givens) for c, g in enumerate(row))


class FullRaceIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Entering the client runs the lifespan, which warms the real quantum worker.
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def check_solver_result(self, result, player, algorithm, metric, givens, size, box):
        """The SolverResult fields SolverPanel, RaceView, RaceChart and Results read."""
        self.assertEqual(result["player"], player)
        self.assertEqual(result["algorithm"], algorithm)
        self.assertEqual(result["status"], "done", result.get("reason"))
        self.assertIsNone(result["reason"])
        self.assertTrue(result["correct"])
        self.assertTrue(is_valid_solution(result["solution"], givens, size, box))
        self.assertGreaterEqual(result["time_ms"], 0)
        self.assertEqual(result["search_cost"]["metric"], metric)
        self.assertIsInstance(result["search_cost"]["value"], int)
        self.assertGreater(result["search_cost"]["value"], 0)

    def play(self, level):
        size, box, algorithm, metric = LEVELS[level]
        client = self.client

        # LevelSelect: the level list routes easy -> Grover, hard -> QAOA.
        levels = {lv["id"]: lv for lv in client.get("/levels").json()}
        self.assertEqual(levels[level]["quantum_algorithm"], algorithm)
        self.assertEqual(levels[level]["size"], size)

        # POST /game: a fresh puzzle from the generator, answer kept server-side.
        game = client.post("/game", json={"level": level}).json()
        self.assertEqual(set(game), {"game_id", "level", "size", "box", "board"})
        self.assertEqual((game["size"], tuple(game["box"])), (size, box))
        givens, game_id = game["board"], game["game_id"]
        self.assertIn(0, sum(givens, []))
        answer = engine.get(game_id).solution
        self.assertTrue(is_valid_solution(answer, givens, size, box))

        # RaceView: watch the WebSocket, then start the race like the browser does.
        with client.websocket_connect(f"/ws/{game_id}") as ws:
            race = client.post(f"/game/{game_id}/solve").json()
            finished, events = set(), []
            while finished != {"classical", "quantum"}:
                event = ws.receive_json()
                events.append(event)
                if event.get("player") in ("classical", "quantum") and event["status"] == "done":
                    finished.add(event["player"])
        self.assertTrue(any(e.get("event") == "race_started" for e in events))
        self.assertTrue(any(e.get("player") == "quantum" and e["status"] == "running" for e in events))
        live_quantum = next(e for e in events if e.get("player") == "quantum" and e["status"] == "done")
        self.assertEqual(live_quantum["search_cost"], race["quantum"]["search_cost"])

        classical, quantum = race["classical"], race["quantum"]
        self.check_solver_result(classical, "classical", "ml", "checks", givens, size, box)
        self.assertIsNone(classical["quantum"])
        self.check_solver_result(quantum, "quantum", algorithm, metric, givens, size, box)
        self.assertEqual(quantum["solution"], answer)

        # Quantum panel charts: GroverChart (easy) / QAOAChart (hard) and their label.
        q = quantum["quantum"]
        self.assertIn(q["mode"], ("ideal", "noisy", "mitigated"))
        self.assertGreater(q["qubits"], 0)
        self.assertGreater(q["circuit_depth"], 0)
        if algorithm == "grover":
            counts, searched = q["measurement_counts"], q["searched_cells"]
            self.assertTrue(counts)
            self.assertLessEqual(len(counts), 16)
            self.assertTrue(all(len(bits) == 2 * len(searched) and set(bits) <= {"0", "1"} for bits in counts))
            self.assertIsNone(q["cost_history"])
        else:
            history = q["cost_history"]
            self.assertTrue(history)
            self.assertTrue(all(isinstance(v, (int, float)) for v in history))
            # search_cost counts every evaluation of every step, COBYLA restart
            # and board attempt; cost_history is the final attempt's steps.
            self.assertLessEqual(len(history), quantum["search_cost"]["value"])
            self.assertTrue(0.0 <= q["approximation_ratio"] <= 1.0)
            for (r, c), value in zip(quantum["sub_cells"], quantum["sub_values"]):
                self.assertEqual(givens[r][c], 0)
                self.assertEqual(value, answer[r][c])

        # Human panel: a correct board is accepted, a broken one is not.
        wrong = [row[:] for row in answer]
        wrong[0][0], wrong[0][1] = wrong[0][1], wrong[0][0]
        self.assertFalse(client.post(f"/game/{game_id}/submit", json={"board": wrong}).json()["correct"])
        reply = client.post(f"/game/{game_id}/submit", json={"board": answer, "time_ms": 1}).json()
        self.assertTrue(reply["correct"])
        self.assertGreaterEqual(reply["time_ms"], 0)

        # Results screen: all three players side by side.
        results = client.get(f"/game/{game_id}/results").json()
        self.assertEqual(set(results), {"game_id", "level", "human", "classical", "quantum"})
        self.assertEqual((results["game_id"], results["level"]), (game_id, level))
        self.assertTrue(results["human"]["correct"])
        self.assertEqual(results["classical"]["search_cost"], classical["search_cost"])
        self.assertEqual(results["quantum"]["search_cost"], quantum["search_cost"])

        # Cost comparison (benchmarks/cost.py) agrees with the race.
        comparison = client.get(f"/game/{game_id}/comparison").json()
        self.assertEqual(comparison["level"], level)
        self.assertEqual(comparison["classical"]["value"], classical["search_cost"]["value"])
        if algorithm == "grover":
            grover = comparison["grover"]
            self.assertEqual(grover["empty_cells"], len(q["searched_cells"]))
            self.assertEqual(grover["search_space"], 4 ** len(q["searched_cells"]))
            self.assertEqual(grover["measured_searches"], quantum["search_cost"]["value"])
            self.assertTrue(grover["measured_matches_theory"])
        else:
            qaoa = comparison["qaoa"]
            self.assertEqual(qaoa["circuit_evaluations"], quantum["search_cost"]["value"])
            self.assertTrue(qaoa["quantum_found_the_answer"])
            self.assertTrue(qaoa["classical_found_the_answer"])

    def test_easy_game_end_to_end_with_real_grover(self):
        self.play("easy")

    def test_hard_game_end_to_end_with_real_qaoa(self):
        self.play("hard")

    def test_every_frontend_api_call_has_a_backend_route(self):
        """client.js and backend/main.py agree on every path the browser uses."""
        source = CLIENT_JS.read_text()
        called = {re.sub(r"\$\{[^}]+\}", "{id}", path)
                  for path in re.findall(r"request\(\s*[`'\"](/[^`'\"]*)", source)}
        called.add("/ws/{id}")  # watchRace opens the WebSocket
        self.assertTrue({"/game", "/game/{id}/solve", "/game/{id}/submit", "/game/{id}/results"} <= called)
        served = {re.sub(r"\{[^}]+\}", "{id}", route.path) for route in app.routes}
        self.assertEqual(called - served, set())


if __name__ == "__main__":
    unittest.main()
