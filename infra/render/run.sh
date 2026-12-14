#!/usr/bin/env bash
# Runs as the umbra user: migrate, bootstrap, then API + worker + beat. If any process exits,
# the others are stopped and the container exits non-zero so Render restarts it.
set -euo pipefail
cd /app/backend

UMBRA_DB_ROLE=owner python manage.py migrate --noinput
UMBRA_DB_ROLE=owner python manage.py setup_db_roles
python manage.py bootstrap_admin
if [ "${UMBRA_SEED_DEMO_USERS:-0}" = "1" ]; then
  python manage.py seed_users  # needs UMBRA_DEMO_PASSWORD, otherwise a random one is printed
fi

pids=()
stop() { kill -TERM "${pids[@]}" 2>/dev/null || true; wait || true; }
trap 'stop; exit 0' TERM INT

redis-server --bind 127.0.0.1 --port 6379 --protected-mode yes \
  --save "" --appendonly no --dir "${UMBRA_TMP_ROOT:-/tmp/umbra}" &
pids+=($!)

for _ in $(seq 1 30); do
  if redis-cli -h 127.0.0.1 -p 6379 ping 2>/dev/null | grep -q PONG; then
    break
  fi
  sleep 1
done
redis-cli -h 127.0.0.1 -p 6379 ping 2>/dev/null | grep -q PONG

celery -A config worker -Q analysis,media,ml,celery \
  --concurrency "${UMBRA_WORKER_CONCURRENCY:-1}" --loglevel INFO \
  --max-memory-per-child "${UMBRA_WORKER_MAX_MEMORY_KB:-700000}" &
pids+=($!)
celery -A config beat --loglevel INFO --schedule "${UMBRA_TMP_ROOT:-/tmp/umbra}/celerybeat-schedule" &
pids+=($!)
gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" \
  --workers "${WEB_CONCURRENCY:-2}" --timeout 180 --access-logfile - &
pids+=($!)

set +e
wait -n
code=$?
echo "A process exited with status $code; stopping the service." >&2
stop
exit "$code"
