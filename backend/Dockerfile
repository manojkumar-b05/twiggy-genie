# Twiggy Genie backend image.
# Build from the REPOSITORY ROOT so the dataset JSON files can be copied in:
#   docker build -f backend/Dockerfile -t twiggy-genie-api .
#   docker run -p 8000:8000 -e LLM_API_KEY=... twiggy-genie-api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATASET_DIR=/app \
    SQLITE_PATH=/app/backend/data/twiggy.db \
    PORT=8000

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r ./backend/requirements.txt

COPY backend/ ./backend/
COPY restaurants.json dishes.json intents.json ./

# Run as a non-root user; the SQLite fallback file lives under /app/backend/data.
RUN useradd --create-home --uid 10001 twiggy \
    && mkdir -p /app/backend/data \
    && chown -R twiggy:twiggy /app
USER twiggy

WORKDIR /app/backend
EXPOSE 8000

# Single worker on purpose: the Genie agent calls the MCP server on this same
# instance, and the default SQLite fallback is a single file.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
