#!/bin/sh

export PYTHONPATH=/usr/src/fastapi
cd /usr/src/fastapi

# Running Gunicorn with Uvicorn worker
gunicorn src.main:app \
    --workers 1 \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --log-level info \
    --access-logfile - \
    --error-logfile -
