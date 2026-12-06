# Контекст сборки — корень репозитория: бэкенд ставит ML-пакет `ivi-ml` из ../ml
# (deploy/compose.dev.yaml: context: .., dockerfile: backend/Dockerfile).
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv
# ../ml относительно /app — это /ml; ставится в venv обычным пакетом (--no-editable).
COPY ml/pyproject.toml /ml/pyproject.toml
COPY ml/ivi_ml /ml/ivi_ml
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
ARG SEARCH_DENSE=true
RUN if [ "$SEARCH_DENSE" = "true" ]; then uv sync --locked --no-dev --no-editable --extra ml; else uv sync --locked --no-dev --no-editable; fi
ENV SEARCH_DENSE=${SEARCH_DENSE}
ENV PATH="/app/.venv/bin:$PATH"
COPY backend/src ./src
COPY backend/scripts ./scripts
COPY backend/migrations ./migrations
COPY backend/log-config.yaml backend/alembic.ini ./
EXPOSE 8000
CMD ["sh", "-ec", "alembic upgrade head && exec uvicorn src.main:app --host 0.0.0.0 --port 8000"]
