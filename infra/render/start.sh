#!/usr/bin/env bash
# Render entrypoint (runs as root): make the persistent disk writable, then drop privileges.
set -euo pipefail
store="${UMBRA_STORE_ROOT:-/var/lib/umbra/store}"
tmp="${UMBRA_TMP_ROOT:-/tmp/umbra}"
mkdir -p "$store" "$tmp"
chown umbra:umbra "$store" "$tmp"
chmod 0700 "$store"
export HOME=/home/umbra USER=umbra LOGNAME=umbra
exec setpriv --reuid=umbra --regid=umbra --init-groups --inh-caps=-all /app/infra/render/run.sh
