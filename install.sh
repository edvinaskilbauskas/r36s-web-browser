#!/usr/bin/env bash
#
# Puts EddieKBrowser, the web browser for the R36S, onto the console's memory card. Linux and macOS.
#
#   ./install.sh                     find the card, ask, download, install
#   ./install.sh /path/to/EASYROMS   use this games partition
#   ./install.sh --zip FILE          install a zip you already have
#   ./install.sh --uninstall         remove the browser again
#   ./install.sh --yes               do not ask
#
# It only touches ports/webbrowser, and EddieKBrowser.sh in ports and tools (called
# Web Browser.sh before version 0.13.0).
# Your games, saves, bookmarks and downloads stay as they are.
#
# Everything is in functions and main runs last, so a download that breaks off
# half way does nothing. Works with the old bash 3.2 of macOS.
#
set -euo pipefail

REPO="edvinaskilbauskas/r36s-web-browser"
URL="https://github.com/$REPO/releases/latest/download/r36s-web-browser.zip"
TMP=""
NAME="EddieKBrowser.sh" WAS="Web Browser.sh"

say() { printf '%s\n' "$*"; }
die() { printf '\nError: %s\n' "$*" >&2; exit 1; }
cleanup() { if [ -n "$TMP" ]; then rm -rf "$TMP"; fi; }

ask() {     # question -> 0 for yes. Reads the terminal even when piped from curl.
  local answer=""
  [ "$YES" = 1 ] && return 0
  if ! { exec 3< /dev/tty; } 2> /dev/null; then die "nobody to ask: add --yes to go ahead"; fi
  printf '%s [y/N] ' "$1"
  read -r answer <&3 || true
  exec 3<&-
  case "$answer" in [yY]|[yY][eE][sS]) return 0 ;; *) return 1 ;; esac
}

is_games() {    # does this folder look like the console's games partition?
  local n=0 d
  [ -d "$1/ports" ] || return 1
  for d in gb gba gbc nes snes psx bios megadrive n64 tools; do
    if [ -d "$1/$d" ]; then n=$((n + 1)); fi
  done
  [ "$n" -ge 3 ]
}

mount_card() {      # Linux: the card may be plugged in but not opened yet
  command -v lsblk > /dev/null && command -v udisksctl > /dev/null || return 0
  lsblk -rpno NAME,LABEL,MOUNTPOINT 2> /dev/null | while read -r dev label where; do
    if [ "$label" = EASYROMS ] && [ -z "$where" ]; then
      udisksctl mount -b "$dev" > /dev/null 2>&1 || true
    fi
  done
}

find_games() {
  local d
  for d in /Volumes/* "/run/media/${USER:-}"/* "/media/${USER:-}"/* /media/* /mnt/*; do
    if is_games "$d"; then printf '%s\n' "$d"; fi
  done | sort -u
}

pick_card() {
  local found count
  if [ "$(uname -s)" = Linux ]; then mount_card; fi
  found="$(find_games)"
  if [ -z "$found" ]; then
    die "no games partition found.

  1. Start the console once with this card: the first start creates the partition.
  2. Put the card in this computer and open the drive called EASYROMS.
  3. Run this again, or name the folder yourself:  install.sh /path/to/EASYROMS"
  fi
  count="$(printf '%s\n' "$found" | wc -l | tr -d ' ')"
  if [ "$count" != 1 ]; then
    die "more than one games partition found. Name the one to use:

$(printf '%s\n' "$found" | sed 's/^/  install.sh "/; s/$/"/')"
  fi
  CARD="$found"
}

check_writable() {
  local probe="$CARD/ports/.webbrowser-test.$$"
  if ! ( : > "$probe" ) 2> /dev/null; then
    die "$CARD cannot be written to.

  Check the lock switch on the card adapter. If that is not it, the card's file
  system may be damaged and mounted read-only: copy your saves off it, then repair
  it (Windows: right-click the drive, Properties, Tools, Check. macOS: Disk Utility,
  First Aid. Linux: fsck.exfat on the unmounted partition)."
  fi
  rm -f "$probe"
}

checksum() {
  if command -v sha256sum > /dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1
}

uninstall() {
  local d
  [ -d "$CARD/ports/webbrowser" ] || [ -f "$CARD/ports/$NAME" ] || [ -f "$CARD/ports/$WAS" ] || die "the browser is not installed on $CARD"
  ask "Remove the browser, with its bookmarks and settings, from $CARD?" || { say "Nothing changed."; exit 0; }
  rm -rf "$CARD/ports/webbrowser"
  for d in ports tools; do
    rm -f "$CARD/$d/$NAME" "$CARD/$d/$WAS" "$CARD/$d/._$NAME" "$CARD/$d/._$WAS"
  done
  sync
  say "Removed. Games you downloaded are still there."
}

install() {
  local zip="$ZIP" want got list new old d
  command -v unzip > /dev/null || die "unzip is missing. Install it first (for example: sudo apt install unzip)"
  new="unknown"; old="none"
  if [ -f "$CARD/ports/webbrowser/VERSION" ]; then old="$(cat "$CARD/ports/webbrowser/VERSION")"
  elif [ -d "$CARD/ports/webbrowser" ]; then old="an earlier one"; fi
  TMP="$(mktemp -d)"
  if [ -z "$zip" ]; then
    command -v curl > /dev/null || die "curl is missing"
    say "Downloading the latest release..."
    zip="$TMP/r36s-web-browser.zip"
    curl -fL --progress-bar "$URL" -o "$zip" || die "the download failed. Check your connection and try again."
    want="$(curl -fsSL "$URL.sha256" | cut -d ' ' -f 1)" || die "could not download the checksum"
    got="$(checksum "$zip")"
    [ -n "$want" ] && [ "$want" = "$got" ] || die "the download is damaged (checksum differs). Try again."
  fi
  [ -f "$zip" ] || die "no such file: $zip"
  unzip -q "$zip" -d "$TMP/files" || die "$zip is not a working zip file"
  [ -f "$TMP/files/ports/webbrowser/browser.py" ] || die "$zip is not a release of this browser"
  if [ -f "$TMP/files/ports/webbrowser/VERSION" ]; then new="$(cat "$TMP/files/ports/webbrowser/VERSION")"; fi

  say ""
  say "  Card:       $CARD"
  say "  Installed:  $old"
  say "  New:        $new"
  say ""
  ask "Install?" || { say "Nothing changed."; exit 0; }

  # Releases carry the launcher under its old name, which older versions need to update.
  for d in ports tools; do
    if [ -f "$TMP/files/$d/$WAS" ]; then mv "$TMP/files/$d/$WAS" "$TMP/files/$d/$NAME"; fi
  done
  list="$(cd "$TMP/files" && find . -type f)"
  printf '%s\n' "$list" | while IFS= read -r f; do
    mkdir -p "$CARD/$(dirname "$f")"
    cat "$TMP/files/$f" > "$CARD/$f"
    # macOS may leave a "._name" file next to it, which the console would list.
    rm -f "$CARD/$(dirname "$f")/._$(basename "$f")"
  done || die "copying failed. Is the card full?"
  for d in ports tools; do rm -f "$CARD/$d/$WAS" "$CARD/$d/._$WAS"; done
  sync
  printf '%s\n' "$list" | while IFS= read -r f; do
    cmp -s "$TMP/files/$f" "$CARD/$f" || exit 1
  done || die "the card did not store the files correctly. It may be failing: back up your saves."

  say "Done. $new is on the card, and every file was checked."
  say ""
  say "  1. Eject the card in your file manager, then put it back in the console."
  say "  2. Connect: Options > Wifi"
  say "  3. Open:    Ports > EddieKBrowser"
}

usage() { sed -n '3,13s/^# \{0,1\}//p' "$0" 2> /dev/null || say "See https://github.com/$REPO"; }

main() {
  CARD="" ZIP="" YES=0 REMOVE=0
  while [ $# -gt 0 ]; do
    case "$1" in
      -h|--help) usage; exit 0 ;;
      -y|--yes) YES=1 ;;
      --uninstall) REMOVE=1 ;;
      --zip) [ $# -gt 1 ] || die "--zip needs a file"; ZIP="$2"; shift ;;
      -*) die "unknown option: $1 (try --help)" ;;
      *) CARD="${1%/}" ;;
    esac
    shift
  done
  trap cleanup EXIT
  if [ -z "$CARD" ]; then pick_card
  elif ! is_games "$CARD"; then
    die "$CARD does not look like the console's games partition (it should have 'ports', 'gb', 'nes'... in it)"
  fi
  check_writable
  if [ "$REMOVE" = 1 ]; then uninstall; else install; fi
}

main "$@"
