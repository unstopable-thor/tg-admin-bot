#!/usr/bin/env sh
set -eu

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Running database migrations..."
  alembic upgrade head || {
    echo "Migration failed. If the database was created with AUTO_CREATE_TABLES=true, stamp the revision:"
    echo "  alembic stamp head"
    exit 1
  }
fi

exec python -m tgbot --host 0.0.0.0 --port "${PORT:-8000}"
