FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEEPEVAL_TELEMETRY_OPT_OUT=1 DEEPEVAL_AUTO_TRACE=0 DEEPEVAL_DISABLE_DOTENV=1
COPY evaluation/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY evaluation /app/evaluation
