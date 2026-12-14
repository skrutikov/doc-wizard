ARG PYTHON_VERSION=3.10
FROM python:${PYTHON_VERSION}-slim
ARG WITH_MLFLOW=false
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 KNOWLEDGE_BASE_DIR=/data/knowledge
WORKDIR /app
COPY backend/requirements-container.txt .
RUN pip install --no-cache-dir -r requirements-container.txt && pip install --no-cache-dir torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
# Only the explicit local tracing build includes the MLflow SDK.
RUN if [ "$WITH_MLFLOW" = "true" ]; then pip install --no-cache-dir mlflow-skinny==3.18.1; fi
COPY backend/src /app/src
EXPOSE 5001
CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "5001"]
