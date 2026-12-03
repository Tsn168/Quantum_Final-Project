# syntax=docker/dockerfile:1
#
# Frontend: build the React app, serve it with nginx, and reverse-proxy the
# API + WebSocket to the backend container. One public origin means no CORS
# allowlist to keep in sync and wss:// works without extra TLS config.
#
# Build from the repository root:  docker build -f frontend/Dockerfile .

FROM node:22-alpine AS build

WORKDIR /app

# Install dependencies first so this layer is cached across source edits.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

# Relative API paths: the same origin serves both the SPA and the API.
# react-scripts 5 is incompatible with Node >= 22's OpenSSL 3 defaults unless
# asked for the legacy provider.
ENV CI=true \
    NODE_OPTIONS=--openssl-legacy-provider
RUN npm run build


FROM nginx:1.27-alpine AS runtime

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/build /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget --quiet --tries=1 --spider http://127.0.0.1/healthz || exit 1
