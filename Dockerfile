FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# Install dependencies only (skip building root project as a package)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Copy backend code
COPY backend ./backend

# Ensure the persistent volume mount directory exists
RUN mkdir -p /data

EXPOSE 8000

CMD ["sh", "-c", "uv run --no-sync python -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]