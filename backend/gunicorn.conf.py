"""Gunicorn configuration for the MediTrust API (production)."""

import os

# Each process owns a model, SHAP background and retrieval index. Start small,
# then raise GUNICORN_WORKERS only after measuring peak memory per process.
bind = os.getenv("GUNICORN_BIND") or f"0.0.0.0:{os.getenv('PORT') or '8000'}"
workers = int(os.getenv("GUNICORN_WORKERS", "1"))
worker_class = "uvicorn.workers.UvicornWorker"
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = 100

# Request logging is handled by the app middleware (with request ids), so the
# gunicorn access log would only duplicate it.
accesslog = None
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
capture_output = True
