#!/bin/bash
# Sets Karu-tube up in this folder: Python packages, config.json, the server's key. Changes nothing outside the folder.
#   ./install.sh             the folder
#   ./install.sh service     also makes it start with the computer (a systemd service; asks for sudo)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
ROOT=$PWD
PY=${PYTHON:-python3}
"$PY" -c 'import sys; sys.exit("Karu-tube needs Python 3.11 or newer") if sys.version_info < (3, 11) else None'

[ -x venv/bin/python ] || "$PY" -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt

if [ ! -f config.json ]; then cp config.example.json config.json; echo "Made config.json: put your name and time zone in it."; fi
mkdir -p data && chmod 700 data
if [ ! -s data/token ]; then (umask 077; venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > data/token); echo "Made the server's key: data/token (keep it to yourself)."; fi
(cd server && ../venv/bin/python -c 'import config; print("config.json is fine:", config.OWNER, "·", config.TZ)')

if [ "${1:-}" = service ]; then
  sed "s|@USER@|$(id -un)|g; s|@ROOT@|$ROOT|g" deploy/karu-tube.service | sudo tee /etc/systemd/system/karu-tube.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable --now karu-tube
  echo "Running. Open http://127.0.0.1:8720 on this machine."
else
  echo "To try it:  cd server && ../venv/bin/uvicorn app:app --host 127.0.0.1 --port 8720 --no-proxy-headers"
fi
