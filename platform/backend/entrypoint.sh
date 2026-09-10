#!/bin/sh
# Wait for Postgres, migrate, seed the first admin, then hand over to the CMD.
#
# Migrations run here rather than in a separate one-shot service so that
# `docker compose up` on a clean machine is genuinely the only command needed
# (FR-7.1).
set -e

echo '{"level":"INFO","logger":"entrypoint","msg":"waiting for database"}'
until python - <<'PY'
import socket, sys, os
host = os.environ.get("POSTGRES_HOST", "db")
port = int(os.environ.get("POSTGRES_PORT", "5432"))
sock = socket.socket()
sock.settimeout(2)
try:
    sock.connect((host, port))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
do
  sleep 1
done

echo '{"level":"INFO","logger":"entrypoint","msg":"running migrations"}'
alembic upgrade head

echo '{"level":"INFO","logger":"entrypoint","msg":"ensuring admin user"}'
python -m scripts.create_admin

exec "$@"
