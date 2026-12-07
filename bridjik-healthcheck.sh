#!/usr/bin/env bash
set -euo pipefail

SERVICE=bridjik.service
HEALTH_URL=http://127.0.0.1:8001/health

if ! systemctl is-active --quiet "$SERVICE"; then
  systemctl restart "$SERVICE"
  sleep 3
fi

curl -fsS --max-time 5 "$HEALTH_URL" >/dev/null
