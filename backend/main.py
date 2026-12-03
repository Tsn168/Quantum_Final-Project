"""HTTP API entry point for the QuSud Race backend.

Endpoints follow docs/api-contract.md. Game logic lives in backend/game_engine.py;
the cost-comparison payloads live in benchmarks/cost.py (Rayu).
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.game_engine import GameEngine, shutdown_quantum_worker, warm_quantum_worker
from benchmarks.cost import results_screen_payload

logger = logging.getLogger(__name__)

# "warming" -> "ready" or "failed"; reported by /health so a deploy can be
# diagnosed without reading container logs.
_WARMUP: dict[str, str] = {"state": "warming"}


# In production the browser is served from a different origin (the frontend
# container), so the allowlist has to come from the environment.
def _cors_origins() -> list[str]:
    raw = os.getenv("QUSUD_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


class GameRequest(BaseModel):
    level: str


class SubmitRequest(BaseModel):
    board: list[list[int]]
    time_ms: float | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm the quantum worker in the background so the app answers /health
    # immediately. Warming imports Qiskit + Aer; doing it inline meant no
    # connection was accepted until it finished, so a platform health probe
    # could time out and report the container as unreachable.
    def _warm() -> None:
        try:
            warm_quantum_worker()
            _WARMUP["state"] = "ready"
        except Exception as error:  # noqa: BLE001 - per-solve errors are reported
            _WARMUP.update(state="failed", error=f"{type(error).__name__}: {error}")
            logger.warning("quantum worker did not warm up: %s", error)

    asyncio.create_task(asyncio.to_thread(_warm))
    yield
    shutdown_quantum_worker()


app = FastAPI(title="QuSud Race API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
engine = GameEngine()

# The React build, when this process also serves the SPA. The single-container
# image copies it here; in the nginx deployment the directory does not exist
# and nginx serves the app instead.
STATIC_DIR = Path(os.getenv("QUSUD_STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))


@app.get("/health")
def health() -> dict:
    """Liveness probe, plus whether the quantum worker is usable yet.

    Stays 200 as long as the API answers: a failed warm-up is reported per
    solve, and a container platform should not restart a server that can
    serve pages just because the simulator is unavailable.
    """
    return {"status": "ok", "warmup": dict(_WARMUP)}


def _session_or_404(game_id: str) -> None:
    try:
        engine.get(game_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"Unknown game: {game_id}") from error


@app.get("/levels")
def list_levels() -> list[dict]:
    """Easy / Hard with grid size and the quantum algorithm each one uses."""
    return engine.levels()


@app.post("/game")
def create_game(request: GameRequest) -> dict:
    """Generate a fresh board without exposing its answer to the browser."""
    try:
        return engine.create_game(request.level)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/game/{game_id}/solve")
async def solve_game(game_id: str) -> dict:
    """Start the race: classical and quantum solvers run in parallel."""
    _session_or_404(game_id)
    return await engine.solve(game_id)


@app.post("/game/{game_id}/submit")
def submit_human(game_id: str, request: SubmitRequest) -> dict:
    """Check the human player's finished board."""
    _session_or_404(game_id)
    try:
        return engine.submit(game_id, request.board, request.time_ms)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/game/{game_id}/results")
def get_results(game_id: str) -> dict:
    """The three-way comparison for the results screen."""
    _session_or_404(game_id)
    return engine.results(game_id)


@app.get("/game/{game_id}/comparison")
def get_comparison(game_id: str) -> dict:
    """The cost comparison the results screen shows (Rayu, benchmarks/cost.py).

    Separate from `/results` so the existing contract keeps its exact shape:
    this endpoint adds the Grover √N-vs-N block (Easy) or the QAOA
    approximation-ratio block (Hard) on top of it.
    """
    _session_or_404(game_id)
    results = engine.results(game_id)
    return results_screen_payload(results["level"], results)


@app.websocket("/ws/{game_id}")
async def race_updates(websocket: WebSocket, game_id: str) -> None:
    """Push live race progress: the current state first, then each change."""
    await websocket.accept()
    try:
        queue = engine.subscribe(game_id)
    except KeyError:
        await websocket.close(code=4404, reason="Unknown game")
        return
    try:
        for event in engine.snapshot(game_id):
            await websocket.send_json(event)
        while True:
            await websocket.send_json(await queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        engine.unsubscribe(game_id, queue)


# ── SPA (single-container deployment only) ────────────────────────────────────
#
# Registered last and added only when the build is present, so the nginx
# deployment keeps its existing behaviour: there, every API route above is the
# whole app and nginx answers the page requests.

if STATIC_DIR.is_dir():
    _INDEX = STATIC_DIR / "index.html"

    # Every path the browser fetches as data rather than as a page. A 404 on
    # one of these stays JSON so the client sees a real error.
    _API_PREFIXES = ("/game", "/levels", "/ws", "/health")

    def _is_api_path(path: str) -> bool:
        return path == "/game" or path.startswith(_API_PREFIXES)

    def _spa_page() -> FileResponse:
        # index.html carries the hashed asset names, so a stale copy hides a
        # deploy. The hashed files under /static are cacheable for a year.
        return FileResponse(_INDEX, headers={"Cache-Control": "no-cache"})

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        """Serve a real build file, otherwise index.html for client-side routes."""
        requested = (STATIC_DIR / full_path).resolve()
        if full_path and requested.is_file() and STATIC_DIR in requested.parents:
            headers = {"Cache-Control": "public, max-age=31536000, immutable"} \
                if full_path.startswith("static/") else None
            return FileResponse(requested, headers=headers)
        return _spa_page()

    @app.exception_handler(StarletteHTTPException)
    async def _api_404(request, error: StarletteHTTPException):
        """Unknown API paths still answer JSON; page paths fall back to the SPA.

        The frontend treats a non-2xx as a failure, so a mistyped /game/<id>
        must not return index.html with a 200 — that would parse as HTML and
        fail confusingly instead of surfacing the bad request.
        """
        if error.status_code == 404 and not _is_api_path(request.url.path):
            return _spa_page()
        return JSONResponse({"detail": error.detail}, status_code=error.status_code)
