FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir kafka-python psycopg2-binary redis pydantic-settings loguru
COPY sentiment_persistence/src ./sentiment_persistence/src
ENV PYTHONPATH=/app/sentiment_persistence/src
ENV PYTHONUNBUFFERED=1
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import persistence.config" || exit 1
CMD ["python", "-m", "persistence.main"]
