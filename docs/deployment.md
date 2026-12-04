# Deploying QuSud Race with Coolify

The repo ships a two-service Docker Compose stack (`docker-compose.yaml`):

| Service | Image content | Public |
| ------- | ------------- | ------ |
| `frontend` | React build served by nginx, which also proxies the API | Yes, port `80` |
| `backend` | FastAPI + Qiskit/Aer solvers | No, internal port `8000` |

Everything the browser calls (`/levels`, `/game`, `/game/{id}/…`, `/ws/{id}`,
`/health`) is proxied by nginx to `backend:8000`. That gives one origin, so
there is no CORS allowlist to maintain, TLS is terminated once by Coolify's
proxy, and `wss://` works without extra configuration.

---

## 1. Requirements check

- **One backend replica.** Game sessions, WebSocket subscribers, and the warm
  quantum child process live in process memory. Two replicas would answer
  `404` for half the games. Scale with CPU/memory, not replica count.
- **Memory.** Grover runs a 32-qubit matrix-product-state simulation and QAOA
  up to 20 qubits. The compose file caps the backend at 2 GiB; a 2 vCPU /
  2 GiB server runs it comfortably.
- **No database, no migrations, no persistent volume.** All session state is
  in-memory and deliberately disposable.

## 2. Create the Coolify resource

There are two supported shapes. **Use the single container unless you have a
reason not to** — it is one service, one domain, and no proxy configuration to
get wrong.

### Option A — single container (recommended for Coolify)

`Dockerfile` (repository root) builds the React app and copies it into the
FastAPI image, so one process serves both the page and the API on port 9333.

1. **+ New** → **Resource** → **Private Repository (with GitHub App)** (or
   Public Repository) → pick `Tsn168/Quantum_Final-Project`.
2. **Build Pack**: `Dockerfile`.
3. **Branch**: `main`.
4. **Dockerfile Location**: `/Dockerfile` (repository root).
5. **Ports Exposes**: `9333`.
6. Save.

The API paths (`/levels`, `/game/...`, `/ws/...`) are registered before the
catch-all that serves `index.html`, so they keep working. Unknown API paths
still return **JSON 404s**; only page paths fall back to the SPA.

### Option B — two containers (nginx + backend)

Use `docker-compose.yaml` when you want nginx in front (long-cache headers on
assets, a `/healthz` probe that does not touch the backend, and the backend
sealed on an internal network).

1. Same as above, but **Build Pack**: `Docker Compose`.
2. **Docker Compose Location**: `/docker-compose.yaml` (repository root).

With this shape the domain goes on the **`frontend`** service on port 80. The
backend has no domain and no published port.

## 3. Set the domain

**Option A (single container):** put the domain on the one application and let
Coolify derive the port from the Dockerfile's `EXPOSE 9333`:

```
https://quantum.rayucode.com
```

**Option B (compose):** put the domain on the **`frontend`** service only,
with the internal port spelled out:

```
https://quantum.rayucode.com:80
```

Never attach a domain to the `backend` service. It has no published port, and
routing the domain there gives `404 {"detail":"Not Found"}` on `/` because
FastAPI has no page routes.

Enable **HTTPS** (Let's Encrypt). Behind Cloudflare, set SSL/TLS mode to
**Full** — *Flexible* causes redirect loops and 502s with this stack.

> WebSocket note: Coolify's Traefik proxy forwards WebSocket upgrades out of
> the box, but **Gzip compression must be off** for the connection to survive.
> A known Coolify issue (coollabsio/coolify#4002) is fixed by disabling Gzip.
> If you enable compression in the resource's **Advanced** settings, the race
> stream will connect and then stall. Verify with step 5 (expect `101`).
> Our nginx does not enable gzip, so the only place it can be switched on is
> Coolify's own proxy settings.

## 4. Environment variables

Set these on the application (Option A) or the **backend** service
(Option B). Defaults are already correct, so this step is optional unless you
tune it.

| Variable | Default | Meaning |
| -------- | ------- | ------- |
| `QUSUD_GROVER_TIMEOUT` | `60` | Seconds before an Easy race reports `did_not_finish` |
| `QUSUD_QAOA_TIMEOUT` | `120` | Seconds before a Hard race reports `did_not_finish` |
| `QUSUD_GROVER_MAX_BLANKS` | `3` | Empty cells Grover searches itself (space grows as `4^n`) |
| `QUSUD_CORS_ORIGINS` | localhost only | Only needed if the API is served from a *different* origin than the SPA |

Leave `REACT_APP_API_URL` **unset** for the frontend. The production bundle
resolves the API relative to its own origin (verified: no `localhost` string
is baked into `build/static/js`). Setting it to an absolute URL would
downgrade the setup to cross-origin and require CORS again.

Changes to `REACT_APP_API_URL` require a **rebuild**, not just a restart, since
it is compiled into the bundle. `QUSUD_*` variables are read at runtime.

## 5. First deploy and verification

Deploy, then check in this order. The backend's health check has a 180 s
`start-period` because warming the quantum worker imports Qiskit + Aer; a
failed first probe is normal.

```bash
# 1. TLS + SPA
curl -I https://qusud.example.com/

# 2. Backend reachable through the proxy
curl -s https://qusud.example.com/health          # {"status":"ok","warmup":{"state":"ready"}}
curl -s https://qusud.example.com/levels

# 3. A real Easy race end to end
GAME=$(curl -s -X POST https://qusud.example.com/game \
  -H 'Content-Type: application/json' -d '{"level":"easy"}' | jq -r .game_id)
curl -s -X POST https://qusud.example.com/game/$GAME/solve | jq '.quantum.status'
curl -s https://qusud.example.com/game/$GAME/comparison | jq .level

# 4. WebSocket upgrade (expect HTTP/1.1 101)
curl -i -N -H "Connection: Upgrade" -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" \
  https://qusud.example.com/ws/$GAME
```

Then open the site in a browser: pick **Easy**, confirm the classical and
quantum panels both finish, and the results screen renders both charts. Repeat
for **Hard** (QAOA is slower to warm than Grover).

## 6. Rollback

No database and no persisted state means rollback is a redeploy:

1. In Coolify, open the resource → **Deployments** → choose the previous
   successful deployment → **Redeploy**.
   Or point the resource at the previous commit SHA and redeploy.
2. Verify with the step-5 checks.
3. In-flight games are lost on restart by design; players get a new puzzle.

Time to roll back: about one image pull + container start, well under 5
minutes. There is nothing to restore.

## 7. Known operational limits

These are properties of the project, not the deployment:

- **Simulator, not hardware.** Both "quantum" players run on Qiskit Aer, so
  wall-clock time reflects simulation cost. The race scores *search/optimization
  cost*, and the results screen labels compute time separately.
- **Sessions are per-container memory.** `MAX_SESSIONS = 500` with FIFO eviction
  (`backend/game_engine.py`). A container restart drops every open game.
- **One long race at a time per backend process.** The quantum worker is a
  single child process behind a lock, so two concurrent races queue for it.
  For a course demo this is intended; for public load, run more backends with
  sticky sessions and accept that a game is pinned to one container.
