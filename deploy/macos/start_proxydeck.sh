#!/bin/bash
set -euo pipefail

REPO="/Volumes/MAC-DATA/workspace/proxydeck"
ENV_FILE="$HOME/.config/proxydeck/env"

if [[ ! -r "$ENV_FILE" ]]; then
  echo "missing readable environment file: $ENV_FILE" >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

cd "$REPO/backend"
exec "$REPO/.venv/bin/python" -m uvicorn app.main:app \
  --host "${PROXYDECK_HOST:-127.0.0.1}" \
  --port "${PROXYDECK_PORT:-8765}"
