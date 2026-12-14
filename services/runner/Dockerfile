# TestNinja runner: one container execution tests one run (Cloud Run Job).
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN uv pip install --system --no-cache .
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "testninja_runner.main"]
