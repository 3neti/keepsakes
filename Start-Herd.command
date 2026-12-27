#!/bin/zsh
set -euo pipefail
umask 077
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ -f "$HOME/InstanceKeepsakes/identity/pg/keycloak.conf" ]]; then
  echo "The persistent Keepsakes identity is configured. Open https://keepsakes.test/ instead."
  exit 0
fi
export PYTHONPATH="$PWD"
export KEEPSAKES_HERD_LAB=1
docker info --format '{{.ServerVersion}}' >/dev/null || { echo "Start Docker Desktop first."; exit 1; }
if [[ -n "$(lsof -nP -iTCP:19443 -iTCP:19444 -sTCP:LISTEN 2>/dev/null)" ]]; then
  echo "A lab port is already in use. Check the existing rehearsal before starting another."
  exit 1
fi
exec .venv/bin/python tests/oidc_flow.py --serve
