FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KNOWLEDGE_BASE_DIR=/data/knowledge
WORKDIR /app
COPY Ingest/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY Ingest/__init__.py Ingest/ingest.py Ingest/bootstrap_index.py /app/Ingest/
COPY Backend/vault.txt /app/seed/
ENTRYPOINT ["python", "-m", "Ingest.ingest"]
