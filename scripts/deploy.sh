#!/usr/bin/env bash
# Deploy su cPanel: pull da GitHub, dipendenze se cambiate, riavvio Passenger.
# Lanciato dal webhook (pollhub/api/deploy_webhook.py) oppure a mano:
#   bash scripts/deploy.sh
# Log: ~/logs/pollytico_deploy.log
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p "$HOME/logs"
exec >>"$HOME/logs/pollytico_deploy.log" 2>&1
echo "=== $(date '+%F %T') deploy ==="

# Un solo deploy alla volta (più push ravvicinati).
exec 9>/tmp/pollytico_deploy.lock
flock -n 9 || { echo "deploy già in corso, esco"; exit 0; }

# Lascia il tempo alla risposta HTTP del webhook di arrivare a GitHub.
sleep 2

PYTHON="${PYTHON:-python}"
VECCHIO="$(git rev-parse HEAD)"
git pull --ff-only origin main
NUOVO="$(git rev-parse HEAD)"

if [ "$VECCHIO" = "$NUOVO" ]; then
  echo "nessuna novità ($NUOVO)"
  exit 0
fi

echo "aggiornato $VECCHIO -> $NUOVO"
if git diff --name-only "$VECCHIO" "$NUOVO" | grep -qx 'requirements.txt'; then
  echo "requirements.txt cambiato: installo le dipendenze"
  "$PYTHON" -m pip install -r requirements.txt
fi

# Passenger riavvia l'app quando tmp/restart.txt cambia data.
mkdir -p tmp
touch tmp/restart.txt
echo "riavvio richiesto, deploy completato"
