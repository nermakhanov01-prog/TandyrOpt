# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN mkdir -p app seeds && touch app/__init__.py seeds/__init__.py \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install . \
    && /opt/venv/bin/pip uninstall -y tandyropt-backend

FROM builder AS dev-builder
RUN /opt/venv/bin/pip install ".[dev]" && /opt/venv/bin/pip uninstall -y tandyropt-backend

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app" \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 1001 tandyr \
    && useradd --system --uid 1001 --gid tandyr tandyr

WORKDIR /app
COPY --chown=tandyr:tandyr alembic.ini pyproject.toml ./
COPY --chown=tandyr:tandyr app ./app
COPY --chown=tandyr:tandyr migrations ./migrations
COPY --chown=tandyr:tandyr seeds ./seeds

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health/live || exit 1

STOPSIGNAL SIGTERM

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-proxy-headers"]

FROM base AS dev
COPY --from=dev-builder /opt/venv /opt/venv
COPY --chown=tandyr:tandyr tests ./tests
USER tandyr

FROM base AS runtime
COPY --from=builder /opt/venv /opt/venv
USER tandyr
