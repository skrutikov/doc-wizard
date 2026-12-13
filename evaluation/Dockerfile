FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEEPEVAL_TELEMETRY_OPT_OUT=YES DEEPEVAL_DISABLE_TRACING=1
COPY evaluation/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY evaluation /app/evaluation
