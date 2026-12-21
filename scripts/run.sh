#!/usr/bin/env bash
# Digger: buduje frontend i uruchamia całość pod http://127.0.0.1:8787 (nasłuch tylko na tym komputerze).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -f .env && -z "${SPOTIFY_CLIENT_ID:-}" ]]; then
  echo "Brak pliku .env — skopiuj .env.example do .env i wpisz SPOTIFY_CLIENT_ID (zob. README)." >&2
  exit 1
fi
if [[ ! -x .venv/bin/uvicorn ]]; then
  echo "Brak środowiska .venv — zob. README, sekcja „Instalacja”." >&2
  exit 1
fi
[[ -d frontend/node_modules ]] || npm --prefix frontend ci
npm --prefix frontend run build

export FRONTEND_URL=/   # po zalogowaniu wracamy na stronę serwowaną przez backend
echo "Digger działa: http://127.0.0.1:8787  (Ctrl+C kończy)"
exec .venv/bin/uvicorn digger.app:main --factory --host 127.0.0.1 --port 8787
