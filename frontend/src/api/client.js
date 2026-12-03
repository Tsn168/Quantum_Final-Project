// client.js
// Owner: Reach
// The only place the frontend talks to the backend. Shapes follow docs/api-contract.md.
//
// All game logic (puzzles, solvers, scoring) runs in the Python backend; start it first:
//   uvicorn backend.main:app --reload        (from the repository root)
// Backend URL (optional):    REACT_APP_API_URL=http://localhost:8000
//
// In a production build the SPA is served by the same origin as the API, so the
// default is a relative path and no cross-origin request (or CORS) is involved.

const API_URL = process.env.REACT_APP_API_URL ??
  (process.env.NODE_ENV === 'production' ? '' : 'http://localhost:8000');

function socketUrl(path) {
  if (API_URL) return `${API_URL.replace(/^http/, 'ws')}${path}`;
  const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${scheme}//${window.location.host}${path}`;
}

async function request(path, options = {}) {
  const res = await fetch(`${API_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) throw new Error(`${options.method || 'GET'} ${path} failed: ${res.status}`);
  return res.json();
}

// POST /game → { game_id, level, size, box, board }
export function createGame(level) {
  return request('/game', { method: 'POST', body: JSON.stringify({ level }) });
}

// POST /game/{id}/solve → { classical: SolverResult, quantum: SolverResult }
export function solveGame(gameId) {
  return request(`/game/${gameId}/solve`, { method: 'POST' });
}

// POST /game/{id}/submit → { correct, time_ms }
export function submitHuman(gameId, board, timeMs) {
  return request(`/game/${gameId}/submit`, {
    method: 'POST',
    body: JSON.stringify({ board, time_ms: timeMs }),
  });
}

// GET /game/{id}/results → { game_id, level, human, classical, quantum }
export function getResults(gameId) {
  return request(`/game/${gameId}/results`);
}

// WS /ws/{id} → live race events, e.g.
//   { player: "quantum", status: "running", algorithm: "qaoa", elapsed_ms: 42 }
//   { player: "quantum", status: "done", time_ms: 61.2, search_cost: {...} }
// Returns a close() function. The full solution still comes from solveGame();
// this stream only carries live status/timing.
export function watchRace(gameId, onEvent) {
  if (typeof WebSocket === 'undefined') return () => {};
  let socket;
  try {
    socket = new WebSocket(socketUrl(`/ws/${gameId}`));
  } catch {
    return () => {};
  }
  socket.onmessage = event => {
    try {
      onEvent(JSON.parse(event.data));
    } catch {
      /* ignore malformed frames */
    }
  };
  socket.onerror = () => {};   // best-effort: REST still delivers the final results
  return () => socket.close();
}
