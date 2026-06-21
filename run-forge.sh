#!/usr/bin/env bash
# Launch Forge with anvil-app-server.
#
# Usage: ./run-forge.sh https://forge.example.com [extra anvil-app-server args...]
#
# No dependencies: the UI is plain Anvil components styled with the vendored
# Tailwind v4 browser build (theme/assets/tailwind.js).
set -euo pipefail

FORGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORIGIN="${1:?Usage: run-forge.sh <origin-url> [extra args...] (e.g. run-forge.sh https://forge.example.com)}"
shift || true

# Tell Forge's server code exactly where the app lives, so forge-config/ ends
# up next to the app even when the folder is named differently from the
# package (which is the case for every app cloned from Anvil). Inherited by
# the App Server's Python worker.
export FORGE_APP_DIR="$FORGE_DIR"

CONFIG_DIR="$FORGE_DIR/forge-config"
mkdir -p "$CONFIG_DIR"
chmod 700 "$CONFIG_DIR"

# Forge's own uplink key: managed apps use it to call forge_send_email.
KEY_FILE="$CONFIG_DIR/uplink_key.txt"
if [ ! -s "$KEY_FILE" ]; then
  (umask 177; openssl rand -hex 24 > "$KEY_FILE")
fi

# Admin secret: generated on first run. We print it only to an interactive
# terminal — never when running under systemd, so it does not get captured in
# the journal. Retrieve it any time with: cat forge-config/admin_secret.txt
SECRET_FILE="$CONFIG_DIR/admin_secret.txt"
if [ ! -s "$SECRET_FILE" ]; then
  (umask 177; openssl rand -hex 24 > "$SECRET_FILE")
fi
if [ -t 1 ]; then
  echo ""
  echo "=== FORGE ADMIN SECRET: $(cat "$SECRET_FILE") ==="
  echo ""
fi

exec anvil-app-server \
  --app "$FORGE_DIR" \
  --origin "$ORIGIN" \
  --ip 127.0.0.1 \
  --disable-tls \
  --uplink-key "$(cat "$KEY_FILE")" \
  "$@"
