#!/bin/bash
# Makes dist/r36s-web-browser.zip (and its checksum): what goes on the games partition.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
for f in app/js/dom.bin app/js/jshost-aarch64 app/render/pagehost-aarch64 app/unpack/unpackhost-aarch64; do
  [ -f "$f" ] || { echo "$f is missing: run native/build.sh first" >&2; exit 1; }
done
mkdir -p dist
python3 - dist/r36s-web-browser.zip <<'PY'
import glob, os, sys, zipfile

files = {}
# Under its old name: versions up to 0.12.0 refuse an update with any other. The browser gives
# it the new one once it runs (update.settle_name), and the installers do so right away.
for launcher in ("ports", "tools"):         # Ports, and Options > Tools
    files[launcher + "/Web Browser.sh"] = "app/EddieKBrowser.sh"
home = "ports/webbrowser/"
for path in glob.glob("app/*.py") + glob.glob("app/fonts/*") + [
        "app/covers.zip", "app/js/dom.bin", "app/js/jshost-aarch64", "app/js/LICENSES.txt",
        "app/render/pagehost-aarch64", "app/render/LICENSES.txt",
        "app/unpack/unpackhost-aarch64", "app/unpack/LICENSES.txt"]:
    files[home + path[4:]] = path
for path in ("LICENSE", "VERSION"):
    files[home + path] = path
with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for name in sorted(files):              # same input, same zip
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
        run = name.endswith(".sh") or "host-" in name
        info.external_attr = (0o100755 if run else 0o100644) << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        with open(files[name], "rb") as fh:
            z.writestr(info, fh.read())
    print("%d files" % len(files))
PY
(cd dist && sha256sum r36s-web-browser.zip | tee r36s-web-browser.zip.sha256)
