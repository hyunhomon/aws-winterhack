FROM ghcr.io/astral-sh/uv:0.12.7 AS uv
FROM python:3.12-slim

COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev

EXPOSE 8000
ENTRYPOINT ["/app/.venv/bin/agentmesh"]
CMD ["run", "all", "--port", "8000"]
