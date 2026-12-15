FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd -r appgroup && \
    useradd -r -g appgroup appuser

COPY --chown=appuser:appgroup . .

USER appuser

CMD ["python", "worker.py"]