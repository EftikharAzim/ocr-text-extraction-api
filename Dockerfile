# Use official Python runtime as base image
FROM python:3.11-slim

# Set working directory in container
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (Docker layer caching optimization)
COPY requirements.txt .

# Install Python dependencies
# --no-cache-dir: Don't cache pip downloads (smaller image)
# Upgrade pip first to avoid potential issues
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
# This comes AFTER pip install so code changes don't invalidate pip cache
COPY main.py .
COPY models/ ./models/
COPY services/ ./services/
COPY utils/ ./utils/
COPY exceptions/ ./exceptions/
COPY config/ ./config/
COPY web/ ./web/
COPY logger.py .
COPY request_context.py .

# Create non-root user for security
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Expose port (Cloud Run expects 8080)
EXPOSE 8080

# Environment variables (can be overridden at runtime)
ENV PORT=8080
ENV WORKERS=1

# Health check for local Docker (Cloud Run ignores this)
# Using curl would be better, but avoiding additional dependencies
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT:-8080}/').read()" || exit 1

# Command to run the application
# --host 0.0.0.0: Listen on all interfaces (required for Cloud Run)
# --port: Uses PORT env var (defaults to 8080)
# --workers: Uses WORKERS env var (defaults to 1, Cloud Run handles scaling)
# --proxy-headers + --forwarded-allow-ips: trust X-Forwarded-For from the
#   Cloud Run load balancer so per-IP rate limiting sees the real client IP,
#   not the proxy's. Without this every client shares one rate-limit bucket.
# --log-level info: Production logging level
CMD sh -c "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --workers ${WORKERS:-1} --proxy-headers --forwarded-allow-ips='*' --log-level info"
