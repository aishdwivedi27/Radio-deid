#!/bin/bash
# Stop De-identification Station (double-click). Always stop the app before shutting down the computer.
APP="$(cd "$(dirname "$0")" && pwd)"
STATION="$(dirname "$APP")"
export DEID_SETTINGS="$STATION/settings.toml"
cd "$APP" || exit 1
"$STATION/venv/bin/python" -m app stop
