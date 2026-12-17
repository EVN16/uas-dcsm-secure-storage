FROM python:3.11-slim

WORKDIR /app

# Install system dependencies if any
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy and install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application proto and storage code
COPY proto/ proto/
COPY storage/ storage/

ENV PYTHONUNBUFFERED=1
ENV STORAGE_PORT=50052
ENV NODE_ROLE=primary

EXPOSE 50052 50053

CMD ["python", "-m", "storage.server"]
