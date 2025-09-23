# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install runtime dependencies
RUN apt-get update \
	&& apt-get install -y --no-install-recommends \
		ca-certificates \
		curl \
	&& rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy dependency definitions first for better layer caching
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY http_to_https_proxy.py /app/http_to_https_proxy.py

# Security: run as non-root
RUN useradd -u 10001 -m appuser
USER appuser

# Default configuration (can be overridden at runtime)
ENV BIND_HOST=0.0.0.0
ENV BIND_PORT=8080
# TARGET_BASE_URL has no default; must be provided at runtime
# ENV TARGET_BASE_URL=

EXPOSE 8080

# Start the Flask app directly
CMD ["python", "/app/http_to_https_proxy.py"] 