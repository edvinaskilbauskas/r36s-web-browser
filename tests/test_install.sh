#!/usr/bin/env bash
# Runs install.sh, or install.ps1 with "pwsh" or "powershell" as second argument,
# against a folder that looks like the console's games partition.
# Usage: tests/test_install.sh ZIP [pwsh|powershell]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ZIP="$1"
PS="${2:-}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
CARD="$WORK/my card"        # with a space, on purpose

native() { if command -v cygpath > /dev/null; then cygpath -w "$1"; else printf '%s\n' "$1"; fi; }
run() {                     # card install|remove [zip]
  if [ -n "$PS" ]; then
    if [ "$2" = remove ]; then "$PS" -NoProfile -ExecutionPolicy Bypass -File "$(native "$ROOT/install.ps1")" -Card "$(native "$1")" -Uninstall -Yes
    else "$PS" -NoProfile -ExecutionPolicy Bypass -File "$(native "$ROOT/install.ps1")" -Card "$(native "$1")" -Zip "$(native "$3")" -Yes; fi
  elif [ "$2" = remove ]; then bash "$ROOT/install.sh" "$1" --uninstall --yes
  else bash "$ROOT/install.sh" "$1" --zip "$3" --yes; fi
}
check() {                   # name command...
  local name="$1"; shift
  if "$@"; then echo "  ok    $name"; else echo "  FAIL  $name"; exit 1; fi
}
refuses() {                 # name expected-words run-arguments...
  local name="$1" words="$2"; shift 2
  if run "$@" > "$WORK/out" 2>&1 || ! tr -s '\r\n ' '   ' < "$WORK/out" | grep -q "$words"; then
    cat "$WORK/out"; echo "  FAIL  $name"; exit 1
  fi
  echo "  ok    $name"
}
gone() { local f; for f in "$@"; do [ ! -e "$f" ] || return 1; done; }
unix_file() { [ "$(head -c 3 "$1")" = "#!/" ] && ! grep -q $'\r' "$1"; }

mkdir -p "$CARD"/{ports/othergame,tools,gb,nes,snes,bios} "$WORK/not a card/ports"
echo save > "$CARD/gb/game.sav"
echo other > "$CARD/ports/othergame/data"
echo other > "$CARD/ports/Other Game.sh"

refuses "refuses a folder that is not the card" "does not look" "$WORK/not a card" install "$ZIP"
refuses "refuses to remove what is not there" "not installed" "$CARD" remove
echo junk > "$WORK/junk.zip"
refuses "refuses a broken zip" "not a working zip" "$CARD" install "$WORK/junk.zip"
check "nothing was left behind" gone "$CARD/ports/webbrowser"

run "$CARD" install "$ZIP"
for f in ports/EddieKBrowser.sh tools/EddieKBrowser.sh ports/webbrowser/{browser.py,VERSION,js/jshost-aarch64,render/pagehost-aarch64}; do
  check "installed $f" test -s "$CARD/$f"
done
check "launcher has Unix line ends" unix_file "$CARD/ports/EddieKBrowser.sh"
check "no second launcher under the old name" gone "$CARD/ports/Web Browser.sh" "$CARD/tools/Web Browser.sh"

echo old > "$CARD/ports/Web Browser.sh"         # as versions up to 0.12.0 left it
echo bookmarks > "$CARD/ports/webbrowser/data.json"
echo damaged > "$CARD/ports/webbrowser/browser.py"
run "$CARD" install "$ZIP" > /dev/null
check "installing again repairs files" grep -q import "$CARD/ports/webbrowser/browser.py"
check "the launcher of an older version goes" gone "$CARD/ports/Web Browser.sh"
check "bookmarks are kept" grep -q bookmarks "$CARD/ports/webbrowser/data.json"

run "$CARD" remove
check "removed" gone "$CARD/ports/webbrowser" "$CARD/ports/EddieKBrowser.sh" "$CARD/tools/EddieKBrowser.sh"
check "games and other ports are untouched" cmp <(cat "$CARD/gb/game.sav" "$CARD/ports/othergame/data" "$CARD/ports/Other Game.sh") <(printf 'save\nother\nother\n')
echo; echo "all checks passed"
