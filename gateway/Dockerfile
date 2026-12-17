FROM python:3.11-slim

WORKDIR /app

# Install system dependencies if any
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy and install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application proto and gateway code
COPY proto/ proto/
COPY gateway/ gateway/

ENV PYTHONUNBUFFERED=1
ENV GATEWAY_PORT=50051
ENV PRIMARY_ADDRESS=primary:50052
ENV BACKUP_ADDRESS=backup:50053
ENV CERTS_DIR=/app/certs
ENV AUDIT_LOG_FILE=/app/logs/audit.jsonl

EXPOSE 50051

CMD ["python", "-m", "gateway.server"]
