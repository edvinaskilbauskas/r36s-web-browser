"""Cookies and what websites store, kept on the card between two starts. Only if the reader wants that.

Whoever has the card can use these logins, so this is off unless it is switched on.
"""

import http.cookiejar
import json
import os
import time

import engine
import net

FIELDS = ("name", "value", "domain", "path", "secure", "expires", "domain_specified", "domain_initial_dot", "path_specified")
MAX_COOKIES, MAX_STORED = 2000, 2 * 1024 * 1024
WHILE = 30 * 86400              # seconds that cookies "for this session" are kept


class Logins:
    def __init__(self, path):
        self.path, self.on, self.last = path, False, None

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                saved = json.load(fh)
            now = time.time()
            for c in saved["cookies"][:MAX_COOKIES]:
                if c["expires"] > now:
                    net.COOKIES.set_cookie(http.cookiejar.Cookie(
                        0, str(c["name"]), None if c["value"] is None else str(c["value"]), None, False, str(c["domain"]),
                        bool(c["domain_specified"]), bool(c["domain_initial_dot"]), str(c["path"]), bool(c["path_specified"]),
                        bool(c["secure"]), int(c["expires"]), bool(c.get("session")), None, None,
                        {"HttpOnly": None} if c.get("hidden") else {}))
            for origin, box in saved["stored"].items():
                engine.STORAGE[("local", str(origin))] = {str(k): str(v) for k, v in box.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def save(self):
        if not self.on:
            return
        now, cookies = time.time(), []
        with net.COOKIES._cookies_lock:
            held = list(net.COOKIES)
        for c in held[-MAX_COOKIES:]:
            if c.expires is not None and c.expires <= now:
                continue
            one = {k: getattr(c, k) for k in FIELDS}
            if c.expires is None or c.discard:      # rounded, so that the file does not change all the time
                one["expires"], one["session"] = int((now + WHILE) // 86400 + 1) * 86400, True
            if any(k.lower() == "httponly" for k in c._rest):
                one["hidden"] = True
            cookies.append(one)
        room, stored = MAX_STORED, {}
        for (kind, origin), box in list(engine.STORAGE.items()):
            box = dict(box) if kind == "local" else {}
            room -= sum(len(k) + len(v) for k, v in box.items())
            if box and room > 0:
                stored[origin] = box
        text = json.dumps({"cookies": cookies, "stored": stored})
        if text == self.last:
            return
        try:
            with open(os.open(self.path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(self.path + ".tmp", self.path)
            self.last = text
        except OSError as exc:
            print("cannot save the logins:", exc)

    def forget(self):
        """Take the file away. What is in memory lasts until the browser closes."""
        self.last = None
        for path in (self.path, self.path + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass

    def sign_out(self):
        self.forget()
        net.COOKIES.clear()
        engine.STORAGE.clear()
