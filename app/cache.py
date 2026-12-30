"""Style sheets, scripts and pictures of websites, kept on the memory card.

Follows what each server allows (Cache-Control, Expires, ETag). Pages themselves
are never kept. Files are sorted by the site you were on, so that one site cannot
find out whether you visited another by timing a shared file.

Every file carries a checksum: after a power cut a card may hand back anything.
"""

import email.utils
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import zlib

import net

FOLDER = None                   # set by the app; None: keep nothing
MAX_BYTES, MAX_FILES = 40 * 1024 * 1024, 800
MAX_FILE = 2 * 1024 * 1024
MAX_CODE = 8 * 1024 * 1024      # a compiled script, unpacked
MAGIC = b"R36S1 "
LOCK = threading.Lock()
_since = [0, 0]                 # bytes and files written since the last tidy()


def _path(url, site):
    return os.path.join(FOLDER, hashlib.sha256((site + "\n" + url).encode("utf-8", "replace")).hexdigest()[:40])


def _load(path):
    try:
        with open(path, "rb") as fh:
            head = fh.readline(20000)
            body = fh.read(MAX_FILE + 1)
        if not head.startswith(MAGIC):
            return None
        info = json.loads(head[len(MAGIC):].decode("utf-8"))
        if len(body) != info["size"] or zlib.crc32(body) != info["crc"]:
            return None
        info["body"] = body
        return info
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save(path, info, body):
    head = dict(info, size=len(body), crc=zlib.crc32(body))
    head.pop("body", None)
    temporary = "%s.%d" % (path, threading.get_ident())
    try:
        os.makedirs(FOLDER, exist_ok=True)
        with open(temporary, "wb") as fh:
            fh.write(MAGIC + json.dumps(head).encode("utf-8") + b"\n" + body)
        os.replace(temporary, path)
    except (OSError, TypeError):        # card full or read-only, or just switched off
        try:
            os.remove(temporary)
        except OSError:
            pass
        return
    with LOCK:
        _since[0] += len(body)
        _since[1] += 1
        full = _since[0] > MAX_BYTES // 4 or _since[1] > MAX_FILES // 4
    if full:
        tidy()


def _lifetime(headers):
    """Seconds a file may be used without asking again, or None if it may not be kept."""
    control = (headers.get("Cache-Control") or "").lower()
    if "no-store" in control or headers.get("Set-Cookie") or \
            re.search(r"\*|cookie|authorization", (headers.get("Vary") or "").lower()):
        return None
    asks = headers.get("ETag") or headers.get("Last-Modified")
    if "no-cache" in control:
        return 0 if asks else None
    found = re.search(r"max-age\s*=\s*\"?(\d{1,10})", control)
    age = headers.get("Age") or ""
    if found:
        life = int(found.group(1)) - (int(age) if age.isdigit() else 0)
    else:
        times = [email.utils.parsedate_tz(headers.get(k) or "") for k in ("Date", "Expires", "Last-Modified")]
        date, expires, changed = (email.utils.mktime_tz(t) if t else None for t in times)
        if date and headers.get("Expires"):
            life = expires - date if expires else 0
        elif date and changed:
            life = min(86400, (date - changed) // 10)
        else:
            life = 0
    life = max(0, min(life, 365 * 86400))
    return life if life or asks else None


def _fresh(info):
    # The console has no clock battery. A file "from the future" is asked about again.
    try:
        return 0 <= time.time() - info["time"] < info["life"]
    except (KeyError, TypeError):
        return False


def get(url, site, accept, limit, referer=None, timeout=25, cookies=True,
        cancelled=lambda: False, check=lambda url: url, agent=None):
    """(bytes, content type, final address), from the card if possible."""
    held = path = None
    headers = {"Accept": accept, "Accept-Encoding": "gzip"}
    if agent:
        headers["User-Agent"] = agent
    if FOLDER:
        path = _path(url, site)
        held = _load(path)
        if held:
            check(held["final"])
            if _fresh(held):
                net.STATS["kept"] += 1
                return held["body"], held["type"], held["final"]
            if held.get("etag"):
                headers["If-None-Match"] = held["etag"]
            elif held.get("changed"):
                headers["If-Modified-Since"] = held["changed"]
            else:
                held = None
    try:
        with net.request(url, headers=headers, referer=referer, timeout=timeout, cookies=cookies) as resp:
            check(resp.geturl())
            raw = net.read_limited(resp, limit, cancelled)
            ctype, final = resp.headers.get("Content-Type") or "", resp.geturl()
            whole = resp.status == 200 and resp.isclosed()
            life = _lifetime(resp.headers) if whole else None
            info = {"final": final, "type": ctype, "time": int(time.time()), "life": life,
                    "etag": resp.headers.get("ETag"), "changed": resp.headers.get("Last-Modified")}
    except urllib.error.HTTPError as exc:
        with exc:
            if exc.code != 304 or not held:
                raise
            life = _lifetime(exc.headers)
        net.STATS["kept"] += 1
        if life:
            _save(path, dict(held, time=int(time.time()), life=life), held["body"])
        return held["body"], held["type"], held["final"]
    if path and life is not None and 0 < len(raw) <= MAX_FILE and len(raw) < limit:
        _save(path, info, raw)
    return raw, ctype, final


def load_code(key, site):
    """A script of this site as the engine compiled it earlier, or None."""
    held = _load(_path("compiled " + key, site)) if FOLDER else None
    try:
        unzip = zlib.decompressobj()
        code = unzip.decompress(held["body"], MAX_CODE) if held else None
        return code if code and unzip.eof else None
    except zlib.error:
        return None


def save_code(key, site, code):
    if FOLDER and len(code) <= MAX_CODE:
        packed = zlib.compress(code, 1)
        if len(packed) <= MAX_FILE:
            _save(_path("compiled " + key, site), {}, packed)


def _files():
    out = []
    try:
        with os.scandir(FOLDER) as entries:
            for entry in entries:
                if re.match(r"[0-9a-f]{40}(\.\d+)?$", entry.name):
                    stat = entry.stat()
                    out.append((stat.st_mtime, stat.st_size, entry.path))
    except (OSError, TypeError):
        pass
    return out


def size():
    return sum(f[1] for f in _files())


def tidy():
    """Drop the oldest files once there are too many."""
    with LOCK:
        _since[:] = [0, 0]
        files = sorted(_files(), reverse=True)
        total = sum(f[1] for f in files)
        if total <= MAX_BYTES and len(files) <= MAX_FILES:
            return
        while files and (total > MAX_BYTES * 3 // 4 or len(files) > MAX_FILES * 3 // 4):
            _, length, path = files.pop()
            total -= length
            try:
                os.remove(path)
            except OSError:
                pass


def clear():
    with LOCK:
        for _, _, path in _files():
            try:
                os.remove(path)
            except OSError:
                pass
