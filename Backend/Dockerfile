FROM python:3.10-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 KNOWLEDGE_BASE_DIR=/data/knowledge
WORKDIR /app
COPY Backend/requirements-container.txt .
RUN pip install --no-cache-dir -r requirements-container.txt && pip install --no-cache-dir torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
COPY Backend/src /app/src
EXPOSE 5001
CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "5001"]
