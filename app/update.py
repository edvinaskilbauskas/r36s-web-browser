"""Online updates from the project's GitHub releases.

An update happens in two steps, so that pulling the power never leaves a broken
app behind. While the browser runs, stage() downloads the release, checks it and
unpacks it into .update/. At the next start, before anything else is loaded,
finish() keeps a copy of the old files in .previous/ and moves the new ones into
place, one by one; if it is interrupted, the next start carries on. If the new
version then does not get as far as proven(), the start after that goes back to
the old one.

finish() is what repairs everything else, so the top of this file sticks to the
standard library.
"""

import hashlib
import json
import os
import re
import shutil
import sys
import zipfile

REPO = "edvinaskilbauskas/r36s-web-browser"
API = os.environ.get("BROWSER_UPDATE_API")          # only for the tests
TRUSTED = API or "https://github.com/%s/releases/download/" % REPO
API = API or "https://api.github.com/repos/%s/releases/latest" % REPO
ASSET = "r36s-web-browser.zip"
MAX_FILES, MAX_BYTES = 500, 100 * 1024 * 1024

APP = os.path.dirname(os.path.realpath(__file__))
NEW, OLD = os.path.join(APP, ".update"), os.path.join(APP, ".previous")
PORTS = os.path.dirname(APP)
LAUNCHER, WAS = "EddieKBrowser.sh", "Web Browser.sh"        # releases still use the old name


class UpdateError(Exception):
    pass


def current():
    """The installed version, or "" when running from the source code."""
    try:
        with open(os.path.join(APP, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip()
    except (OSError, ValueError):
        return ""


def numbers(version):
    return [int(n) for n in version.split(".")] if re.match(r"\d+(\.\d+)*$", version) else []


def newer(version):
    """Is this version newer than the installed one?"""
    return bool(current()) and numbers(version) > numbers(current())


# ---------------------------------------------------------------- files
def _place(name):
    """Where a file of the release belongs, or None if it is not wanted here."""
    if name.startswith("ports/webbrowser/"):
        parts = name.split("/")[2:]
        if parts and all(re.match(r"[\w-][\w. -]*$", p) for p in parts) and parts[0] not in ("data.json", "history.json", "open.json", "listen.json", "tube.json", "downloads.json", "logins.json", "data.json.bak", "reports", "log.txt", "log-before.txt", "log-downloads.txt"):
            return os.path.join(APP, *parts)
    elif name in [folder + "/" + launcher for folder in ("ports", "tools") for launcher in (LAUNCHER, WAS)]:
        folder = PORTS if name.startswith("ports/") else os.path.join(os.path.dirname(PORTS), "tools")
        # Only refresh launchers that are there: the user may have removed one.
        return next((path for path in (os.path.join(folder, LAUNCHER), os.path.join(folder, WAS)) if os.path.exists(path)), None)
    raise UpdateError("The release contains an unexpected file: " + name)


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(path + ".tmp", path)


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _listing(folder):
    """What ready.json, always written last, says about a folder; None if incomplete."""
    try:
        return json.loads(_read(os.path.join(folder, "ready.json")).decode("utf-8"))
    except (OSError, ValueError):
        return None


def _finished(folder):
    """Remove a folder; without ready.json first, so that a half removed one does not count."""
    if os.path.exists(os.path.join(folder, "ready.json")):
        os.remove(os.path.join(folder, "ready.json"))
    shutil.rmtree(folder, ignore_errors=True)


def _move(folder, name):
    """Move one file into place. Fine if that already happened before a power cut."""
    source, target = os.path.join(folder, "files", name), _place(name)
    if target and os.path.exists(source):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:                            # memory cards have no permissions to set
            if os.path.exists(target):
                os.chmod(source, os.stat(target).st_mode & 0o777)
            elif "host-" in name:
                os.chmod(source, 0o755)
        except OSError:
            pass
        os.replace(source, target)


def _apply(names):
    if _listing(OLD) is None:
        shutil.rmtree(OLD, ignore_errors=True)
        kept = {}
        for name in names:
            target = _place(name)
            kept[name] = bool(target and os.path.exists(target))
            if kept[name]:
                _write(os.path.join(OLD, "files", name), _read(target))
        _write(os.path.join(OLD, "ready.json"), json.dumps(kept).encode("utf-8"))
    for name in names:
        _move(NEW, name)
    _finished(NEW)


def _go_back(kept):
    for name, existed in kept.items():
        if existed:
            _move(OLD, name)
        elif _place(name) and os.path.exists(_place(name)):
            os.remove(_place(name))
    _finished(OLD)


def finish():
    """Called first at every start. Puts a waiting update in place and starts it."""
    tried = os.path.join(OLD, "tried")
    try:
        names, kept, result = _listing(NEW), _listing(OLD), None
        if names is not None:
            _apply(names)
            result = "updated"
        elif kept is not None and os.path.exists(tried):
            _go_back(kept)
            result = "restored"
        elif kept is not None:
            _write(tried, b"")          # the new version's first start
        else:
            for leftover in (NEW, OLD):
                if os.path.exists(leftover):
                    shutil.rmtree(leftover, ignore_errors=True)
    except Exception as exc:            # never let the updater stop the browser
        print("update:", type(exc).__name__, exc)
        return
    if result:
        print("update:", result, current())
        os.environ["BROWSER_UPDATE"] = result
        restart()


def restart():
    sys.stdout.flush()
    sys.stderr.flush()
    first = os.path.join(APP, "start.py")       # versions up to 0.16.0 have none; one of them may just have come back
    if not os.path.exists(first):
        first = os.path.join(APP, "browser.py")
    os.execv(sys.executable, [sys.executable, "-u", "-B", first] + sys.argv[1:])


def proven():
    """The new version runs: the old one is not needed any more."""
    if os.path.exists(OLD):
        _finished(OLD)


def _started():
    """Changes with every start of the console."""
    try:
        return _read("/proc/sys/kernel/random/boot_id").decode("ascii").strip()
    except (OSError, ValueError):
        return ""


def settle_name():
    """The browser used to be called Web Browser: give its launchers the new name.

    The games menu reads its list when the console starts, so the old launcher has to keep
    working until then. It goes at the first start through the new one after that.
    True if the new name is new to the user.
    """
    note, fresh = os.path.join(APP, ".renamed"), False
    try:
        for folder in (PORTS, os.path.join(os.path.dirname(PORTS), "tools")):
            old, new = os.path.join(folder, WAS), os.path.join(folder, LAUNCHER)
            if not os.path.exists(old) or b"webbrowser" not in _read(old):
                continue
            if not os.path.exists(new):
                # The note first: cut off after the launcher, the next start would drop the old one too early.
                _write(note, _started().encode("ascii"))
                _write(new, _read(old))
                os.chmod(new, os.stat(old).st_mode & 0o777)
                fresh = True
            elif os.path.basename(os.environ.get("BROWSER_LAUNCHER", "")) == LAUNCHER and \
                    (not os.path.exists(note) or _read(note).decode("ascii", "replace") != _started()):
                os.remove(old)
    except OSError as exc:              # a full or worn card; the old name does its job
        print("cannot rename the launcher:", exc)
    return fresh


# ---------------------------------------------------------------- network
class Release:
    def __init__(self, info):
        self.version = str(info.get("tag_name") or "").lstrip("v")
        if not numbers(self.version):
            raise UpdateError("The latest release has no usable version number.")
        assets = {a.get("name"): a for a in info.get("assets") or []}
        try:
            self.url = assets[ASSET]["browser_download_url"]
            self.sum_url = assets[ASSET + ".sha256"]["browser_download_url"]
            self.size = int(assets[ASSET].get("size") or 0)
        except KeyError:
            raise UpdateError("The latest release is not complete yet. Try again later.")
        if not (self.url.startswith(TRUSTED) and self.sum_url.startswith(TRUSTED)):
            raise UpdateError("The release points somewhere else. Nothing was changed.")
        lines = [re.sub(r"[*`#]|\]\([^)]*\)|\[", "", line).strip() for line in (info.get("body") or "").splitlines()]
        self.notes = "\n".join(line for line in lines if line and not line.startswith("Install:"))[:600]


def latest(cancelled=lambda: False):
    """Ask GitHub for the newest release. Sends nothing but the request itself."""
    import net
    try:
        with net.request(API, headers={"Accept": "application/vnd.github+json"}, cookies=False, timeout=15) as resp:
            return Release(json.loads(net.read_limited(resp, 1024 * 1024, cancelled).decode("utf-8")))
    except net.urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("There is no published version to update to right now. Try again later.")
        if exc.code in (403, 429):
            raise UpdateError("GitHub is not answering more questions from this network for now. Try again in an hour.")
        raise


def stage(release, progress, cancelled=lambda: False):
    """Download, check and unpack a release, ready for the next start."""
    import net
    _finished(NEW)
    os.makedirs(NEW)
    try:
        with net.request(release.sum_url, cookies=False) as resp:
            wanted = net.read_limited(resp, 1000, cancelled).decode("ascii", "replace").split()[:1]
        path = os.path.join(NEW, ASSET)
        net.download(net.Result("file", release.url, source=release.url, data=None, referer=None),
                     path, progress, cancelled)
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(net.CHUNK), b""):
                digest.update(block)
        if wanted != [digest.hexdigest()]:
            raise UpdateError("The download arrived damaged. Nothing was changed. Try again.")
        names = []
        with zipfile.ZipFile(path) as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            if len(members) > MAX_FILES or sum(m.file_size for m in members) > MAX_BYTES:
                raise UpdateError("The release is too big.")
            for m in members:
                if cancelled():
                    raise net.Cancelled()
                if _place(m.filename):
                    _write(os.path.join(NEW, "files", m.filename), zf.read(m))
                    names.append(m.filename)
            if zf.read("ports/webbrowser/VERSION").decode("utf-8").strip() != release.version \
                    or "ports/webbrowser/browser.py" not in names:
                raise UpdateError("The release is not what it says it is. Nothing was changed.")
        os.remove(path)
        _write(os.path.join(NEW, "ready.json"), json.dumps(names).encode("utf-8"))
    except BaseException:
        _finished(NEW)
        raise
