# syntax=docker/dockerfile:1
#
# Backend: FastAPI + the Qiskit/Aer simulation stack.
# Build from the repository root:  docker build -f backend/Dockerfile .
#
# Python 3.12 is required: Mitiq 1.1.0 supports >=3.11,<3.13 and caps NumPy
# below 2.5 (see backend/requirements.txt).

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# libgomp is what qiskit-aer's compiled simulator links against at runtime;
# gcc is only needed if a wheel is unavailable for this platform.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# Only what the server imports at runtime: the API, the solvers, the cost
# payloads. Tests, docs and the frontend are excluded via .dockerignore.
COPY backend/ backend/
COPY quantum/ quantum/
COPY benchmarks/ benchmarks/

# Run unprivileged; the quantum worker is a child of this process.
RUN useradd --create-home --uid 10001 qusud \
    && chown -R qusud:qusud /app
USER qusud

EXPOSE 8000

# One worker on purpose: game sessions, WebSocket subscribers and the warm
# quantum worker live in process memory, so extra workers would answer
# requests for unknown games. Scale by giving the container more CPU.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]

# python:slim has no curl; use the stdlib so the probe adds no dependency.
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
