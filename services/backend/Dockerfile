FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY migrations ./migrations
RUN uv pip install --system --no-cache .
ENV TESTNINJA_MIGRATIONS_DIR=/app/migrations PORT=8080
CMD ["sh", "-c", "uvicorn testninja_backend.main:app --host 0.0.0.0 --port ${PORT}"]
