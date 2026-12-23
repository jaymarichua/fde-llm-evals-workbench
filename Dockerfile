# syntax=docker/dockerfile:1

# Stage 1: build the single-page app.
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: API server that also serves the built app.
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LLM_PROVIDER=mock \
    WORKBENCH_DB_PATH=/data/workbench.db \
    FRONTEND_DIST=/app/frontend/dist

WORKDIR /app
COPY pyproject.toml constraints.txt README.md LICENSE ./
COPY backend ./backend
COPY evals ./evals
RUN pip install --no-cache-dir -c constraints.txt .

COPY --from=frontend /app/frontend/dist ./frontend/dist
COPY docker/entrypoint.sh /usr/local/bin/workbench-entrypoint

RUN useradd --create-home --uid 10001 workbench \
    && mkdir -p /data \
    && chown workbench:workbench /data \
    && chmod +x /usr/local/bin/workbench-entrypoint
USER workbench

EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"

ENTRYPOINT ["workbench-entrypoint"]
