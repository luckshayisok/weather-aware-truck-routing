"""Gunicorn settings for production (used by the Docker image).

A plan waits on OSRM and Open-Meteo for several seconds, so each worker runs
threads: one slow plan does not block health checks or other requests."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
# A cold plan with via-route fallback can take ~15 s; leave generous headroom.
timeout = 90
graceful_timeout = 20
keepalive = 5
accesslog = "-"
