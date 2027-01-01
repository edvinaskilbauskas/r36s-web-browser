#!/usr/bin/env python3
"""Downloads every free game in app/homebrew.py and every app in app/apps.py, and compares it with its sum. Needs the internet, about 750 MB.

    scripts/check_catalog.py [NAME...]
"""

import hashlib
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
import apps  # noqa: E402
import homebrew  # noqa: E402


def look(game):
    try:
        with urllib.request.urlopen(game.url, timeout=60) as reply:
            raw = reply.read()
    except OSError as exc:
        return "%s: %s" % (game.name, exc)
    if len(raw) != game.size or hashlib.sha256(raw).hexdigest() != game.sum:
        return "%s: another file than expected, %d bytes" % (game.name, len(raw))
    return ""


def main():
    chosen = [g for g in homebrew.GAMES + apps.APPS if g.name in sys.argv[1:] or not sys.argv[1:]]
    with ThreadPoolExecutor(4) as pool:
        wrong = [w for w in pool.map(look, chosen) if w]
    print("\n".join(wrong) or "all %d are there" % len(chosen))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
