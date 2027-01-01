#!/bin/bash
#
# EddieKBrowser launcher for dArkOS / ArkOS handhelds.
# Goes in <games partition>/ports/, with the app in ports/webbrowser/. A copy in
# tools/ works too and shows up under Options > Tools.
#
HERE="$(cd "$(dirname "$0")" && pwd)"
for APP_DIR in "$HERE" "$HERE/webbrowser" /roms/ports/webbrowser /roms2/ports/webbrowser; do
  [ -f "$APP_DIR/browser.py" ] && break
done

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$UID}"
if [ -f /opt/inttools/gamecontrollerdb.txt ]; then
  export SDL_GAMECONTROLLERCONFIG_FILE=/opt/inttools/gamecontrollerdb.txt
fi

# Anything that goes wrong ends up in log.txt, readable from a PC.
# In braces, so that bash has read it all: an update may replace this file meanwhile.
{
  export BROWSER_LAUNCHER="$0"
  START="$APP_DIR/start.py"
  [ -f "$START" ] || START="$APP_DIR/browser.py"
  LOG="$APP_DIR/log.txt"
  [ -f "$LOG" ] && mv -f "$LOG" "$APP_DIR/log-before.txt" 2> /dev/null     # in case that one ended badly
  # A card that is full or cannot be written to must not keep the browser from starting.
  { echo "started" > "$LOG"; } 2> /dev/null || LOG=/tmp/eddiekbrowser-log.txt
  { echo "started" > "$LOG"; } 2> /dev/null || LOG=/dev/null
  export BROWSER_LOG="$LOG"
  python3 -u -B "$START" > "$LOG" 2>&1
  RET=$?
  # 137: ended by the system, for example because there was no memory left. 139: a mistake in a library.
  { echo "ended with status $RET" >> "$LOG"; } 2> /dev/null
  printf "\033c" 2>/dev/null > /dev/tty1
  exit $RET
}
