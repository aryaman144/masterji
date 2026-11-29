# syntax=docker/dockerfile:1
# Masterji: one container on port 3000. Starts with no keys (sample mode). Owner: Aryaman.

# 1. Web build (Shubhra's Vite app). Until web/package.json exists, an empty dist is used
#    and FastAPI serves its built-in fallback home page.
FROM node:22-slim AS web
WORKDIR /web
COPY web/ ./
RUN if [ -f package.json ]; then npm ci && npm run build; else mkdir -p dist; fi

# 2. Runtime: Python 3.12 + FastAPI + Pipecat, dependencies from uv.lock only.
FROM python:3.12-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /uvx /bin/
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    DATABASE_PATH=/data/masterji.sqlite
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
COPY --from=web /web/dist ./web/dist
RUN mkdir -p /data
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:3000/api/health', timeout=2)"
CMD ["uv", "run", "--no-sync", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "3000"]

# 3. Gate tests: the app image plus the dev tools (pytest). Used by scripts/gate.sh, never deployed.
FROM app AS test
RUN uv sync --frozen --no-install-project
CMD ["uv", "run", "--no-sync", "pytest", "-m", "gate", "-q", "-p", "no:cacheprovider"]
