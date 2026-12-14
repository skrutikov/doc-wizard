FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp MLFLOW_ENABLE_TELEMETRY=false DO_NOT_TRACK=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && mkdir -p /data/artifacts \
    && chown -R 10001:10001 /data
COPY . /app/llmops
USER 10001:10001
