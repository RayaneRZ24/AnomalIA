FROM ghcr.io/astral-sh/uv:0.12.1 AS uv
FROM python:3.13-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
# Large CPU wheels can need longer connection/read timeouts on a slow link.
RUN --mount=type=cache,target=/root/.cache/uv UV_HTTP_CONNECT_TIMEOUT=60 UV_HTTP_TIMEOUT=120 UV_CONCURRENT_DOWNLOADS=2 uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv UV_HTTP_CONNECT_TIMEOUT=60 UV_HTTP_TIMEOUT=120 UV_CONCURRENT_DOWNLOADS=2 uv sync --locked --no-dev --no-editable
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd --system --no-create-home --uid 10001 smartops \
    && mkdir -p /app/data/tspulse-profiles \
    && chown 10001:10001 /app/data/tspulse-profiles
USER smartops
EXPOSE 8000
CMD ["uvicorn", "smartops.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
