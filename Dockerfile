FROM python:3.12-slim

# Install ffmpeg for voice processing
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY core/ core/
COPY agent_cloud.py config.py ./

# Create log directory
RUN mkdir -p logs

# Cloud Run uses PORT env var (default 8080)
ENV PORT=8080

# Run the webhook server
CMD ["uvicorn", "agent_cloud:app", "--host", "0.0.0.0", "--port", "8080"]
