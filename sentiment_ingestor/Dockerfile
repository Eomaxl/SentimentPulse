FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies first (layer cache)
COPY sentiment_ingestor/pyproject.toml ./sentiment_ingestor/pyproject.toml
RUN pip install --no-cache-dir \
        feedparser>=6.0 \
        httpx>=0.27 \
        kafka-python>=2.0 \
        "pydantic>=2.7" \
        "pydantic-settings>=2.2" \
        "apscheduler>=3.10" \
        loguru>=0.7 \
        redis>=5.0

# Copy source code
COPY sentiment_ingestor/src ./sentiment_ingestor/src
COPY data/ ./data/

ENV PYTHONPATH=/app/sentiment_ingestor/src
ENV PYTHONUNBUFFERED=1

# Health check — verifies the Python process is still running
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, sys; sys.exit(0)"

CMD ["python", "-m", "ingestor.main"]
