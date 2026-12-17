#!/bin/sh
# Apply database migrations, then start the API. A failed migration aborts the start.
set -e
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
