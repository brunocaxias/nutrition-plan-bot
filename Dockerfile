FROM python:3.13-slim AS builder

ARG UV_VERSION=0.11.25

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

RUN python -m pip install "uv==${UV_VERSION}"

COPY pyproject.toml uv.lock ./
COPY docs/00-project-brief.md docs/00-project-brief.md
COPY alembic.ini ./
COPY migrations/ migrations/
COPY src/ src/

RUN uv sync --frozen --no-dev --no-editable


FROM python:3.13-slim AS runtime

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NUTRITION_BOT_DATA_DIR=/data

RUN apt-get update \
    && apt-get install --no-install-recommends --yes \
        ca-certificates \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-por \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 bot \
    && useradd --uid 10001 --gid bot --no-create-home --shell /usr/sbin/nologin bot \
    && mkdir --parents /app /data \
    && chown bot:bot /data \
    && chmod 0700 /data

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations/ migrations/
COPY --chmod=0755 docker/entrypoint.sh /usr/local/bin/nutrition-bot-entrypoint

USER 10001:10001

VOLUME ["/data"]
STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-m", "nutrition_plan_bot.healthcheck"]

ENTRYPOINT ["nutrition-bot-entrypoint"]
CMD ["nutrition-plan-bot"]
