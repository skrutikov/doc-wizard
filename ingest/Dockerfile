FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KNOWLEDGE_BASE_DIR=/data/knowledge
WORKDIR /app
COPY ingest/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY ingest/__init__.py ingest/ingest.py ingest/bootstrap_index.py /app/ingest/
COPY backend/vault.txt /app/seed/
ENTRYPOINT ["python", "-m", "ingest.ingest"]
