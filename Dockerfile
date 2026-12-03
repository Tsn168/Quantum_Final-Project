# syntax=docker/dockerfile:1
#
# Single container: FastAPI serves the API *and* the React build.
#
# This exists so the whole app can be one Coolify application with one domain
# and no reverse proxy to configure. `docker-compose.yaml` remains the
# two-container option (nginx + backend) for local development.
#
# Build from the repository root:  docker build -f Dockerfile .
# Run:                            docker run -p 8000:8000 qusud-race

# ── Stage 1: build the React app ─────────────────────────────────────────────
FROM node:22-alpine AS frontend

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

# Relative API paths: the same process serves both the SPA and the API.
# react-scripts 5 needs the legacy OpenSSL provider on Node >= 22.
ENV CI=true \
    NODE_OPTIONS=--openssl-legacy-provider
RUN npm run build


# ── Stage 2: FastAPI + the Qiskit stack, with the build inside it ────────────
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# qiskit-aer's compiled simulator links against libgomp at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY quantum/ quantum/
COPY benchmarks/ benchmarks/

# Served by FastAPI at "/" (see backend/main.py).
COPY --from=frontend /app/build /app/static

RUN useradd --create-home --uid 10001 qusud \
    && chown -R qusud:qusud /app
USER qusud

EXPOSE 8000

# Container port only — nothing is published to the host, so this never
# collides with another site on the VPS. Override it with PORT if a host really
# does need a different mapping; Coolify's "Ports Exposes" must match.
ENV PORT=8000

# One worker: sessions and the warm quantum worker live in process memory.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
    CMD python -c "import os,urllib.request,sys; p=os.environ.get('PORT','8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=4).status == 200 else 1)"
