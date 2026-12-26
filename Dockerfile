FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --locked --no-dev --no-install-project --no-cache
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
FROM base AS tools
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --locked --no-install-project --no-cache
COPY src/ src/
COPY migrations/ migrations/
COPY tests/ tests/
COPY alembic.ini ./
USER 10001:10001
ENTRYPOINT ["/app/.venv/bin/python"]
FROM base AS runtime
COPY src/ src/
USER 10001:10001
CMD ["/app/.venv/bin/uvicorn", "sentinel.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
