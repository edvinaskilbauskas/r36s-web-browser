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
  [ -f "$APP_DIR/log.txt" ] && mv -f "$APP_DIR/log.txt" "$APP_DIR/log-before.txt"     # in case that one ended badly
  python3 -u -B "$START" > "$APP_DIR/log.txt" 2>&1
  RET=$?
  printf "\033c" 2>/dev/null > /dev/tty1
  exit $RET
}
