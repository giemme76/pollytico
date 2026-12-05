FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pollhub ./pollhub
COPY scripts ./scripts

EXPOSE 8000
CMD ["gunicorn", "pollhub.api.main:app", "-k", "uvicorn.workers.UvicornWorker", "-b", "0.0.0.0:8000"]
