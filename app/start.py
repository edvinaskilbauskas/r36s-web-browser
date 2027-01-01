#!/usr/bin/env python3
"""Starts the browser, and quickly: Python would compile all of it anew every time.

Python can keep compiled files itself, but not of the file it is started with, and a file cut
short by pulling the power would keep the browser from starting. So all of it goes into one
file, compiled.bin, which only counts if it is whole and belongs to exactly these sources and
this Python. Without it the browser starts as well, just slower.
"""

import hashlib
import importlib.util
import marshal
import os
import subprocess
import sys
import threading
import traceback
from importlib.machinery import SourceFileLoader

import update

APP = os.path.dirname(os.path.realpath(__file__))
KEPT = os.path.join(APP, "compiled.bin")


def sources():
    """Name and content of every part, and a sum of it all."""
    parts, total = {}, hashlib.sha256((sys.version + APP).encode("utf-8"))
    for file in sorted(os.listdir(APP)):
        if file.endswith(".py") and file not in ("start.py", "update.py"):
            with open(os.path.join(APP, file), "rb") as fh:
                parts[file[:-3]] = fh.read()
            total.update(("%s %d " % (file, len(parts[file[:-3]]))).encode("utf-8") + parts[file[:-3]])
    return parts, total.digest()


def load(total):
    """The compiled parts, or None if there are none for these sources."""
    try:
        with open(KEPT, "rb") as fh:
            data = fh.read()
        if data[:32] == total and data[32:64] == hashlib.sha256(data[64:]).digest():
            return marshal.loads(data[64:])
    except (OSError, ValueError, EOFError, TypeError):
        pass
    return None


def keep():
    """Compile everything for the next start."""
    parts, total = sources()
    if load(total) is None:
        data = marshal.dumps({name: compile(raw, os.path.join(APP, name + ".py"), "exec", dont_inherit=True)
                              for name, raw in parts.items()})
        update._write(KEPT, total + hashlib.sha256(data).digest() + data)


class Kept(SourceFileLoader):
    def __init__(self, name, path, code):
        super().__init__(name, path)
        self.code = code

    def get_code(self, name):
        return self.code


class Finder:
    def __init__(self, parts):
        self.parts = parts

    def find_spec(self, name, path=None, target=None):
        code = self.parts.pop(name, None)
        if code is None:
            return None
        file = os.path.join(APP, name + ".py")
        return importlib.util.spec_from_file_location(name, file, loader=Kept(name, file, code))


def keep_later():
    """In a process of its own, so that the browser stays quick meanwhile."""
    def go():
        try:
            subprocess.Popen(["nice", "-n", "15", sys.executable, "-B", os.path.realpath(__file__), "--keep"],
                             stdin=subprocess.DEVNULL, start_new_session=True).wait()
        except OSError:
            pass
    timer = threading.Timer(4, go)
    timer.daemon = True
    timer.start()


def main():
    update.finish()             # before anything else is loaded: it may replace all of it
    try:
        parts = load(sources()[1])
    except OSError:
        parts = None
    kept = bool(parts)          # the finder hands them out, and forgets them
    if kept:
        sys.meta_path.insert(0, Finder(parts))
    try:
        import report
        report.keep_log()
    except Exception:           # without it, a full card may stop the browser. But it starts
        traceback.print_exc()
    import browser
    if not kept:
        keep_later()
    browser.main()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--keep"]:
            keep()
        else:
            main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
