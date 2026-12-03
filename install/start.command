#!/bin/bash
# Start De-identification Station (double-click). Runs the app in the background and opens the browser.
# The app folder is where this file is; the private Python and settings.toml are one level up (SPEC 15.2).
APP="$(cd "$(dirname "$0")" && pwd)"
STATION="$(dirname "$APP")"
export DEID_SETTINGS="$STATION/settings.toml"
cd "$APP" || exit 1
"$STATION/venv/bin/python" -m app start "$@"
