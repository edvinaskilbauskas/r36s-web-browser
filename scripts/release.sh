#!/bin/bash
# Publishes the version in VERSION. Consoles offer it as an update.
#
# GitHub does this by itself once a new version on main passed all tests (.github/workflows/build.yml),
# with --packaged: dist/ is there already. By hand it publishes from this computer at once, without
# waiting for the tests. Needs gh, logged in.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(cat VERSION)"
TAG="v$VERSION"
die() { echo "Error: $*" >&2; exit 1; }

[ "$(git branch --show-current)" = main ] || die "not on the main branch"
[ -z "$(git status --porcelain)" ] || die "there are changes that are not committed"
git fetch -q --tags origin
[ "${1:-}" = --packaged ] || [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "this is not what is on GitHub: push or pull first"
[ -z "$(git tag -l "$TAG")" ] || die "$TAG exists already: raise the number in VERSION"
NOTES="$(awk -v v="## $VERSION" '$0 == v { on = 1; next } /^## / { on = 0 } on' CHANGELOG.md)"
[ -n "$NOTES" ] || die "CHANGELOG.md says nothing about $VERSION"

if [ "${1:-}" != --packaged ]; then
# The helpers are not in git, so make sure they match the source code.
for f in app/js/dom.bin app/js/jshost-aarch64 app/render/pagehost-aarch64 app/unpack/unpackhost-aarch64; do
  if [ ! -f "$f" ] || [ -n "$(find native -type f -newer "$f" -print -quit)" ]; then
    native/build.sh
    break
  fi
done
scripts/package.sh
fi
(cd dist && sha256sum -c r36s-web-browser.zip.sha256)

gh release create "$TAG" --target "$(git rev-parse HEAD)" --title "$TAG" --latest --notes "$NOTES

**Install:** see the [step by step guide](https://github.com/edvinaskilbauskas/r36s-web-browser/blob/main/docs/INSTALL.md)." \
  dist/r36s-web-browser.zip dist/r36s-web-browser.zip.sha256 install.sh install.ps1 install.bat
