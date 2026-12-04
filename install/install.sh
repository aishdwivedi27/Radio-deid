#!/bin/bash
# De-identification Station installer for macOS 13+ (SPEC 15.3, INSTALL_GUIDE B11, F5).
#
#   bash install.sh              first install (run from /Users/Shared/DeidStation/app/install)
#   bash install.sh --update     update (run from .../app-new/install): stop, swap app -> app-old and
#                                app-new -> app, reinstall the private Python from the new wheelhouse, migrate, doctor
#   bash install.sh --uninstall  remove the app, app-old and the private Python; the data folder and
#                                settings.toml are never deleted
#
# Offline: packages come only from wheelhouse/<platform> (--no-index --require-hashes). Nothing here sends
# data anywhere. Non-interactive use (tests, CI): --data-root <folder> --port <n> --yes --no-shortcuts
# Linux is accepted for development and CI only (wheelhouse/linux_x86_64).
set -u

MODE=install
DATA_ROOT=""
PORT=""
YES=0
SHORTCUTS=1
while [ $# -gt 0 ]; do
  case "$1" in
    --update) MODE=update ;;
    --uninstall) MODE=uninstall ;;
    --data-root) DATA_ROOT="$2"; shift ;;
    --port) PORT="$2"; shift ;;
    --yes) YES=1 ;;
    --no-shortcuts) SHORTCUTS=0 ;;
    *) echo "ERROR: unknown option $1"; exit 2 ;;
  esac
  shift
done

APP="$(cd "$(dirname "$0")/.." && pwd)"
STATION="$(dirname "$APP")"
CURRENT="$STATION/app"
SETTINGS="$STATION/settings.toml"
VENV="$STATION/venv"
VENV_PY="$VENV/bin/python"
DESKTOP="$HOME/Desktop"
START_LINK="$DESKTOP/Start De-identification Station.command"
STOP_LINK="$DESKTOP/Stop De-identification Station.command"

say() { echo "$*"; }
fail() { echo "ERROR: $*" >&2; exit 1; }
ask() {  # ask "Question" "default" -> answer on stdout
  if [ "$YES" = 1 ]; then echo "$2"; return; fi
  local answer
  read -r -p "$1 [$2] " answer
  echo "${answer:-$2}"
}
confirm_word() {
  [ "$YES" = 1 ] && return 0
  local answer
  read -r -p "$1 Type $2 to continue: " answer
  [ "$answer" = "$2" ] || fail "Stopped: not confirmed. Nothing was changed."
}

check_os() {
  case "$(uname -s)" in
    Darwin)
      local major
      major="$(sw_vers -productVersion | cut -d. -f1)"
      [ "$major" -ge 13 ] || fail "macOS 13 or later is required (this is $(sw_vers -productVersion)). See guide B1."
      # hw.optional.arm64 is 1 on Apple silicon even inside a Rosetta (x86_64) Terminal
      [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ] \
        || fail "An Apple silicon Mac (M1 or later) is required; Intel Macs are not supported. See guide B1."
      PLATFORM=macosx_arm64
      say "macOS $(sw_vers -productVersion) (Apple silicon): OK" ;;
    Linux)
      PLATFORM=linux_x86_64
      say "Linux: development and CI only (not a supported station platform)" ;;
    *) fail "unsupported system $(uname -s)" ;;
  esac
}

find_python() {
  local candidate
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; then
      PYTHON="$(command -v "$candidate")"
      say "Python 3.12: $PYTHON"
      return
    fi
  done
  fail "Python 3.12 not found. Install it (guide B7) and run this again."
}

read_setting() {  # read_setting key -> value from settings.toml, or empty
  [ -f "$SETTINGS" ] || return 0
  sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\"\{0,1\}\([^\"#]*\)\"\{0,1\}.*/\1/p" "$SETTINGS" | head -n 1 | sed 's/[[:space:]]*$//'
}

check_data_root() {
  [ -d "$1" ] || fail "The data folder $1 does not exist. Create it first (guide B4 or B8) and run this again."
  local lower
  lower="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  for marker in "mobile documents" icloud onedrive dropbox "google drive" googledrive cloudstorage "box sync"; do
    case "$lower" in *"$marker"*) fail "The data folder $1 is inside a cloud-synced folder ($marker). Choose another folder." ;; esac
  done
  local probe="$1/.deid_write_test"
  (echo x > "$probe" && rm -f "$probe") 2>/dev/null || fail "The data folder $1 is not writable."
  say "Data folder $1: exists, writable, not cloud-synced (encryption is checked by the doctor)"
}

init_data_root() {
  local name
  for name in inbox output app_data backups logs; do mkdir -p "$1/$name" || fail "could not create $1/$name"; done
  chmod 700 "$1/app_data" || fail "could not restrict $1/app_data (chmod 700)"
  say "Created inbox, output, app_data, backups, logs in $1; app_data is mode 700 ($(id -un) only)"
}

install_venv() {  # install_venv <release folder>; returns non-zero on failure
  local wheels="$1/wheelhouse/$PLATFORM"
  [ -d "$wheels" ] || { echo "wheelhouse/$PLATFORM is missing from the release" >&2; return 1; }
  rm -rf "$VENV"
  "$PYTHON" -m venv "$VENV" || return 1
  say "Installing packages from the wheelhouse (offline, hash-checked); this takes a few minutes..."
  "$VENV_PY" -m pip install --quiet --disable-pip-version-check --no-index --find-links "$wheels" \
    --require-hashes -r "$1/requirements.lock" || return 1
  say "Private Python environment ready: $VENV"
}

write_settings() {
  local root="${1%/}"
  [ -f "$SETTINGS" ] && cp "$SETTINGS" "$SETTINGS.bak"
  cat > "$SETTINGS" <<EOF
# Written by install.sh (SPEC 15.2). Nothing secret goes in this file.
data_root = "$root"
port = $2
input_roots = ["$root/inbox", "$CURRENT/reference"]  # PACS exports, and the synthetic sample for the install test (guide C7)
EOF
  say "Settings written: $SETTINGS"
}

make_shortcuts() {
  mkdir -p "$DESKTOP"
  printf '#!/bin/bash\nexec "%s/start.command"\n' "$CURRENT" > "$START_LINK"
  printf '#!/bin/bash\nexec "%s/stop.command"\n' "$CURRENT" > "$STOP_LINK"
  chmod +x "$START_LINK" "$STOP_LINK" "$CURRENT/start.command" "$CURRENT/stop.command"
  say "Shortcuts created on $DESKTOP"
}

run_app() {  # run_app <folder> <args...>
  local folder="$1"; shift
  (cd "$folder" && DEID_SETTINGS="$SETTINGS" "$VENV_PY" -m app "$@")
}

stop_station() {
  [ -x "$VENV_PY" ] && [ -f "$SETTINGS" ] || return 0
  run_app "$CURRENT" stop || fail "The app could not be stopped. Stop it (or restart the computer) and run this again."
}

run_doctor() {
  say ""
  say "Doctor check (every line should say PASS; see guide B12):"
  run_app "$CURRENT" doctor
  local code=$?
  [ "$code" = 0 ] || echo "Doctor found a FAIL: stop and contact the consultant." >&2
  return "$code"
}

install_fresh() {
  check_os
  find_python
  [ "$APP" = "$CURRENT" ] || fail "Unzip the release into $CURRENT (guide B10). For an update use --update."
  local default_root default_port root port
  default_root="$(read_setting data_root)"
  [ -n "$default_root" ] || default_root="/Users/Shared/DeidData"
  default_port="$(read_setting port)"
  [ -n "$default_port" ] || default_port=8765
  root="${DATA_ROOT:-$(ask 'Data folder' "$default_root")}"
  port="${PORT:-$(ask 'Port' "$default_port")}"
  case "$port" in ''|*[!0-9]*) fail "Port must be a number from 1024 to 65535 (got $port)." ;; esac
  { [ "$port" -ge 1024 ] && [ "$port" -le 65535 ]; } || fail "Port must be a number from 1024 to 65535 (got $port)."
  [ -d "$root" ] && root="$(cd "$root" && pwd)"
  check_data_root "$root"
  stop_station
  init_data_root "$root"
  install_venv "$CURRENT" || fail "package install failed"
  write_settings "$root" "$port"
  chmod +x "$CURRENT/start.command" "$CURRENT/stop.command"
  [ "$SHORTCUTS" = 1 ] && make_shortcuts
  run_doctor
  exit $?
}

undo_swap() {
  rm -rf "$VENV"
  [ -d "$STATION/venv-old" ] && mv "$STATION/venv-old" "$VENV"
  mv "$CURRENT" "$STATION/app-new"
  mv "$STATION/app-old" "$CURRENT"
}

install_update() {
  check_os
  find_python
  [ "$APP" != "$CURRENT" ] || fail "Unzip the new release into $STATION/app-new and run its installer (guide F4, F5)."
  { [ -d "$CURRENT" ] && [ -f "$SETTINGS" ]; } || fail "No installed station found in $STATION."
  stop_station
  confirm_word "Make the station backup first (guide F2)." YES
  cd "$STATION" || fail "cannot enter $STATION"
  rm -rf "$STATION/app-old" "$STATION/venv-old"
  mv "$CURRENT" "$STATION/app-old" || fail "could not move app to app-old"
  mv "$APP" "$CURRENT" || { mv "$STATION/app-old" "$CURRENT"; fail "could not move $APP to app"; }
  [ -d "$VENV" ] && mv "$VENV" "$STATION/venv-old"
  if ! install_venv "$CURRENT" || ! run_app "$CURRENT" migrate; then
    undo_swap
    fail "Update failed. The previous version is back in place; the database copy taken before migrating is in app_data/pre_upgrade_<time>."
  fi
  rm -rf "$STATION/venv-old"
  chmod +x "$CURRENT/start.command" "$CURRENT/stop.command"
  say "Updated. The previous version is kept in $STATION/app-old for rollback."
  run_doctor
  exit $?
}

uninstall_station() {
  [ "$APP" = "$CURRENT" ] || fail "Run the uninstaller from $CURRENT/install."
  local root
  root="$(read_setting data_root)"
  confirm_word "This removes the app, app-old and the private Python from $STATION. The data folder ($root) and settings.toml are kept." UNINSTALL
  stop_station
  rm -f "$START_LINK" "$STOP_LINK"
  cd "$STATION" || fail "cannot enter $STATION"
  rm -rf "$STATION/venv" "$STATION/venv-old" "$STATION/app-old" "$STATION/app"
  say "Uninstalled. Kept: $SETTINGS and the data folder $root (never deleted by the uninstaller)."
  exit 0
}

case "$MODE" in
  install) install_fresh ;;
  update) install_update ;;
  uninstall) uninstall_station ;;
esac
