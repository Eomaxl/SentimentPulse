FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" asyncpg "redis[hiredis]" pydantic pydantic-settings loguru
COPY sentiment_api/src ./sentiment_api/src
ENV PYTHONPATH=/app/sentiment_api/src
ENV PYTHONUNBUFFERED=1
EXPOSE 8081
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8081/v1/sentiment/health')" || exit 1
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8081"]
