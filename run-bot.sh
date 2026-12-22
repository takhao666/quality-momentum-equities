#!/usr/bin/env bash
# Start the live bot with restart-on-crash keepalive. Key is read from
# ~/.predicted/<slug>.json (mode 600, outside the repo) and never printed.
set -euo pipefail
cd "$(dirname "$0")"
SLUG="predicted-stocks-race-01"
export CT_API_KEY="$(python3 -c "import json,pathlib;print(json.load(open(pathlib.Path.home()/'.predicted/$SLUG.json'))['api_key'])")"
export RACE_COMMIT8="$(git rev-parse HEAD | cut -c1-8)"
export https_proxy="http://127.0.0.1:18081" http_proxy="http://127.0.0.1:18081" HTTPS_PROXY="http://127.0.0.1:18081" HTTP_PROXY="http://127.0.0.1:18081"
export PREDICTED_API_URL="https://predicted.gg"
export BOT_STATE="$HOME/.predicted/$SLUG-state.json"
echo "starting $SLUG bot commit8=$RACE_COMMIT8"
while true; do
  python3 python/bot.py >> "$HOME/.predicted/$SLUG-bot.log" 2>&1 && break
  echo "bot exited rc=$?, restarting in 30s" >> "$HOME/.predicted/$SLUG-bot.log"
  sleep 30
done
