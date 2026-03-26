FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc g++ \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps
RUN pip install --no-cache-dir \
        "transformers>=4.41" \
        torch \
        kafka-python \
        "pydantic>=2.7" \
        "pydantic-settings>=2.2" \
        spacy \
        loguru \
        prometheus-client

# Download spaCy blank English model (no pre-trained weights needed — we use EntityRuler only)
RUN python -m spacy download en_core_web_sm --quiet || true

# Copy source code + assets
COPY sentiment_classifier/src ./sentiment_classifier/src
COPY models/ ./models/
COPY data/ ./data/

ENV PYTHONPATH=/app/sentiment_classifier/src
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import classifier.model; print('ok')" || exit 1

CMD ["python", "-m", "classifier.main"]
