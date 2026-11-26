# Build context is platform/, not platform/recognizer/, because the image needs
# shared/sp_schemas as well (the contract the backend validates against).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8 \
    MODELS_DIR=/models

WORKDIR /app

# The contract first, as its own layer: it changes less often than the pipeline.
COPY shared/sp_schemas /opt/sp_schemas
RUN pip install /opt/sp_schemas

# Only the package and its pyproject: the model files are never baked in. They are
# mounted read-only at /models (see the compose service), so an image carries no weights.
COPY recognizer/pyproject.toml /app/recognizer/pyproject.toml
COPY recognizer/spl_recognizer /app/recognizer/spl_recognizer
RUN pip install "/app/recognizer[onnx,service]"

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "spl_recognizer.service:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
