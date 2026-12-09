# syntax=docker/dockerfile:1
# Lattes Analytics — imagem de runtime (padrão) e estágio de testes (target: test).
ARG PYTHON_IMAGE=python:3.13-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.9.5

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv

# Dependências de produção resolvidas exclusivamente pelo uv.lock.
FROM base AS builder
COPY --chmod=0644 pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# Estágio de testes: Ruff + pytest em Python 3.13 com fixtures sintéticas.
FROM base AS test
ENV RUFF_NO_CACHE=true PYTEST_ADDOPTS="-p no:cacheprovider" PATH=/app/.venv/bin:$PATH
COPY --chmod=0644 pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project
COPY src ./src
COPY tests ./tests
COPY scripts ./scripts
RUN uv sync --frozen \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin tester
USER tester
CMD ["sh", "-c", "ruff check . && ruff format --check . && pytest"]

FROM ${PYTHON_IMAGE} AS runtime
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd --gid "${APP_GID}" app \
    && useradd --uid "${APP_UID}" --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data/input/curriculos /data/storage /data/exports /data/logs \
    && chown app:app /data/storage /data/exports /data/logs
COPY --from=builder /app/.venv /app/.venv
COPY scripts /app/scripts
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LATTES_DATA_DIR=/data
WORKDIR /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "lattes_analytics.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header"]
