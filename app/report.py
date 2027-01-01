"""Problem reports: a text file on the card that says what went wrong, for whoever can fix it.

One is only made when the reader asks for it, and nothing is ever sent. They see all of it, and decide themselves whether to pass
it on. What says something about them is left out: addresses, names of websites, files and networks, and what websites write into
the log (clean). Most of this file is about that.
"""

import faulthandler
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

import memory
import update

APP = os.path.dirname(os.path.realpath(__file__))
KEPT = 10                       # reports on the card
MOST_LOG = 1 << 20              # bytes of log.txt. Then only the newest part stays
REST_LOG = 256 << 10
SHOWN = 14000                   # letters of each log in a report: GitHub takes 65536 in all
STUCK = 20                      # seconds without an answer, after which the log says where the browser is
NEW = "https://github.com/edvinaskilbauskas/r36s-web-browser/issues/new?template=bug.yml"
NAME = re.compile(r"problem-[0-9]{8}-[0-9]{6}\.txt\Z")


# ---------------------------------------------------------------- the log
class Log:
    """Stands in for stdout and stderr, which go to a file on the card. The card may be full, or not writable any more:
    that must never stop the thread that had something to say. Every line gets the seconds since the start."""

    encoding, errors = "utf-8", "replace"

    def __init__(self, fd, began=None):
        self.fd, self.began, self.lock, self.mine = fd, began or time.monotonic(), threading.Lock(), threading.local()

    def write(self, text):
        text = getattr(self.mine, "text", "") + str(text)
        whole, newline, self.mine.text = text.rpartition("\n")
        if newline:
            stamp = "%7.1f  " % (time.monotonic() - self.began)
            self.put("".join(stamp + line + "\n" for line in whole.split("\n")).encode("utf-8", "replace"))
        return len(text)

    def put(self, data):
        with self.lock:
            try:
                os.write(self.fd, data)
                if os.fstat(self.fd).st_size > MOST_LOG:
                    self.shorten()
            except OSError:
                pass

    def shorten(self):
        """The helpers write to the same open file, so they go on behind this as well."""
        with open("/proc/self/fd/%d" % self.fd, "rb") as fh:
            fh.seek(-REST_LOG, 2)
            rest = fh.read().partition(b"\n")[2]
        os.lseek(self.fd, 0, 0)
        os.ftruncate(self.fd, 0)
        os.write(self.fd, b"    0.0  (older lines were dropped)\n" + rest)

    def flush(self):
        pass

    def fileno(self):
        return self.fd

    def isatty(self):
        return False


def keep_log():
    """From now on, print() goes through a Log, and a crash inside of a library says where it was."""
    log = Log(1)
    sys.stdout = sys.stderr = log
    faulthandler.enable(file=2)
    return log


beaten = 0.0


def alive():
    """Called all the time while the browser answers. If that ends, the log says where it got stuck."""
    global beaten
    now = time.monotonic()
    if now - beaten > 5:
        beaten = now
        if isinstance(sys.stderr, Log):
            faulthandler.dump_traceback_later(STUCK, file=2)


# ---------------------------------------------------------------- did it end as it should?
class Mark:
    """A small file that is there while the browser runs."""

    def __init__(self, folder):
        self.path, self.fell = os.path.join(folder, ".running"), False

    def begin(self):
        """True if the last run ended by itself. If the console was switched off meanwhile, that is no news."""
        now = update._started()
        try:
            with open(self.path, encoding="ascii", errors="replace") as fh:
                self.fell = bool(now) and fh.read().strip() == now
        except OSError:
            pass
        try:
            with open(self.path, "w", encoding="ascii") as fh:
                fh.write(now)
        except OSError:
            pass
        return self.fell

    def end(self):
        try:
            os.remove(self.path)
        except OSError:
            pass


# ---------------------------------------------------------------- what has to stay out of it
STAMP = re.compile(r" *\d+\.\d  ")
ADDRESS = re.compile(r"\b(?:https?|wss?|ftp|file|blob|about|javascript):[^\s'\"<>]+|(?<![\w/])//[\w-]+\.[^\s'\"<>]+", re.I)
DATA = re.compile(r"\bdata:[^\s'\"<>]*", re.I)
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NUMBERS = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])|\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b|(?<![\w:])(?:[0-9a-f]{0,4}:){3,7}[0-9a-f]{0,4}(?![\w:])", re.I)
HOST = re.compile(r"(?<![\w.@/-])(?:[a-z0-9_](?:[a-z0-9_-]{0,62})\.)+(?:[a-z][a-z0-9-]{1,30})(?![\w-])", re.I)
ENDS = "py|pyc|bin|txt|json|so|c|h|cpp|js|tmp|part"                 # of our own files, which look like names of websites
OURS = re.compile(r"(?:urllib|http|ssl|socket|json|os|zipfile|zlib|struct|subprocess|threading|queue|ctypes|xml|html|archive|net|update|tube|video|hls|cache|"
                  r"engine|styled|downloads|background|sdl|phone|saves|page|lib[\w-]+)(?:\.\w+)+\Z|(?:[\w-]+\.)+(?:%s)\Z|[\w-]+\.so(?:\.\d+)*\Z" % ENDS)
QUOTED = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"|\u201c([^\u201d\n]*)\u201d")
PATH = re.compile(r"(?<![\w.<)])~?/(?:roms2?|home|root|media|mnt|run|tmp|opt|Users|var|boot)\b.*$")
FILM = re.compile(r"(\[[a-z]+(?::\w+)*\]) \S+")
SEARCH = re.compile(r"(ytsearch\d*:).*")
TAG = re.compile(r"\s+(?=\S)(?!Duration|Stream|Metadata|Side data)[\w -]{2,24}\s*: ")     # title, artist... as ffmpeg shows them
FRAME = re.compile(r"  File \"([^\"]*)\"(, line \d+(?:,? in [\w<>.]+)?)")
# Mistakes of scripts that say nothing but the names in them. All else that websites write into the log stays out.
MISTAKE = re.compile(r"(?:Uncaught |Unhandled |\(in promise\) )*(?:\w{0,30}(?:Error|Exception))?:? ?(?:"
                     r"cannot (?:read|set) property '[\w$-]{1,40}' of (?:undefined|null)|'?[\w$.]{1,60}'? is not (?:defined|a function|iterable|an object|initialized|a constructor)|"
                     r"not (?:a function|an object|a constructor|iterable)|stack overflow|out of memory|interrupted|(?:invalid|unexpected) (?:token|end of (?:input|string))[^\w]{0,12})")
SAYS = re.compile(r"(?:page ready|engine stopped by itself|bad message|ignored navigation)\b")
HELPER = re.compile(r"(?:step|message|dom\.js|job|script|module|eval): ")       # how jshost begins them
ELSEWHERE = re.compile(r"ALSA |SDL|MESA|libEGL|libGL|arm_release|mali|python|Fatal Python error|Current thread|Thread 0x|Timeout \(|Extension modules|  <no Python|"
                       r"cannot drop privileges|note: kernel|ended with status|Segmentation|Killed|  File \"", re.I)


def clean(text, site="", names=(), stamped=None):
    """Lines of a log without what is private. site: the name of a website that may stay. names: words that may not."""
    hidden = sorted({n for n in names if len(n) > 3}, key=len, reverse=True)
    hidden = re.compile("|".join(map(re.escape, hidden)), re.I) if hidden else None
    lines = text.replace("\r", "\n").split("\n")
    if stamped is None:             # versions before 0.36.0 had no times
        stamped = any(STAMP.match(line) for line in lines)
    out, code = [], False
    for line in lines:
        stamp = STAMP.match(line)
        head, line = (stamp.group(), line[stamp.end():]) if stamp else ("", line)
        line = line[:600]           # of which 400 are shown
        frame = FRAME.match(line)
        if frame:                   # of a traceback; the next line is one of the program
            out.append(head + '  File "%s"%s' % (os.path.basename(frame.group(1)) if frame.group(1).endswith(".py") else "?", frame.group(2)))
            code = frame.group(1).endswith(".py")
            continue
        if code and line.startswith("    "):
            out.append(head + line[:200])
            continue
        code = False
        if TAG.match(line):
            continue
        if line.strip("[.]") and not stamp and (not ELSEWHERE.match(line) if stamped else HELPER.match(line)):      # straight from a helper: words of a website, as likely as not
            out.append(_said(line))
        elif line.startswith("js: ") and not SAYS.match(line[4:]):
            out.append(head + "js: " + _said(line[4:]))
        else:
            out.append(head + _plain(line, site, hidden)[:400])
    return "\n".join(out)


def _said(words):
    found = MISTAKE.search(words)
    return found.group().strip() if found and len(found.group()) > 6 else "(%d letters that a website wrote)" % len(words)


def _plain(line, site, hidden):
    def address(m):
        try:
            return "(address on %s)" % site if site and urllib.parse.urlsplit(m.group()).hostname == site else "(address)"
        except ValueError:
            return "(address)"

    def quoted(m):
        words = next(g for g in m.groups() if g is not None)
        if re.match(r"[\w$-]{0,40}\Z", words) or words.startswith("("):
            return m.group()
        end = re.search(r"\.\w{1,5}\Z", words)
        return "'(name)%s'" % (end.group() if end else "")
    line = re.sub(r"^speed: [^:\s]+:", lambda m: m.group() if site and m.group() == "speed: %s:" % site else "speed: (site):", line)
    line = ADDRESS.sub(address, DATA.sub("(data)", line)).replace(APP + os.sep, "")
    if hidden:
        line = hidden.sub("(name)", line)
    line = FILM.sub(r"\1 (film)", SEARCH.sub(r"\1(words)", line))
    line = PATH.sub("(path)", QUOTED.sub(quoted, MAIL.sub("(mail)", line)))
    return HOST.sub(lambda m: m.group() if m.group() == site or OURS.match(m.group()) else "(site)", NUMBERS.sub("(number)", line))


def tail(path, most=SHOWN, **how):
    """The beginning and the end of a log, cleaned. "" if there is none."""
    try:
        with open(path, "rb") as fh:
            raw, size = fh.read(10000), os.fstat(fh.fileno()).st_size
            if size > 70000:                    # the console would need a while for all of it
                fh.seek(size - 60000)
                raw = raw.rpartition(b"\n")[0] + b"\n[...]\n" + fh.read().partition(b"\n")[2]
            else:
                raw += fh.read()
    except OSError:
        return ""
    text = clean(raw.decode("utf-8", "replace"), **how).strip("\n")
    if len(text) <= most:
        return text
    return text[:most // 7].rpartition("\n")[0] + "\n[...]\n" + text[-most * 6 // 7:].partition("\n")[2]


# ---------------------------------------------------------------- the console
def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read(4000).replace("\0", "").strip()


def _try(ask):
    try:
        return str(ask())
    except Exception:               # it says something about the console too, but must not stop the rest
        return "unknown"


def _system():
    out = [dict(line.split("=", 1) for line in _read("/etc/os-release").splitlines() if "=" in line).get("PRETTY_NAME", "?").strip('"')]
    for path in ("/usr/share/plymouth/themes/text.plymouth",):        # where ArkOS and its relatives write their version
        found = os.path.exists(path) and re.search(r"^title=([\w .()-]{1,60})$", _read(path), re.M)
        if found:
            out.insert(0, found.group(1))
    return ", ".join(out)


def _model():
    for path in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        if os.path.exists(path):
            return _read(path)[:80]
    return "not a handheld (%s)" % platform.machine()


def _memory():
    info = memory.known()
    return "%d MB, %d MB can be used, swap %d of %d MB in use" % tuple(n >> 20 for n in (
        info["MemTotal"], info["MemAvailable"], info.get("SwapTotal", 0) - info.get("SwapFree", 0), info.get("SwapTotal", 0)))


def _family():
    """Every process, as {pid: (parent, name)}."""
    found = {}
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open("/proc/%s/stat" % pid, "rb") as fh:
                    head, _, rest = fh.read().rpartition(b")")
                found[int(pid)] = int(rest.split()[1]), head.partition(b"(")[2].decode("ascii", "replace")
            except (OSError, ValueError, IndexError):
                pass
    return found


def _programs():
    def used(pid):
        for line in _read("/proc/%d/status" % pid).splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1]) >> 10
        return 0
    me = os.getpid()
    return ", ".join("%s %d MB" % (name[:12], used(pid)) for pid, (parent, name) in _family().items() if pid == me or parent == me)


def _started_by():
    family, pid, out = _family(), os.getpid(), []
    while pid in family and len(out) < 8:
        out.append(family[pid][1])
        pid = family[pid][0]
    return " > ".join(reversed(out))


def _games_menu():
    import background
    runs = background.game_runs()
    return "not found" if runs is None else "found, and it sees this browser as something it started" if runs else "found, but it did not start this browser"


def _card(path):
    kind = "?"
    best = ""
    for line in _read_all("/proc/mounts").splitlines():
        _, where, system, options = line.split()[:4]
        if (path + "/").startswith(where.rstrip("/") + "/") and len(where) >= len(best):
            best, kind = where, system + (", READ-ONLY" if "ro" in options.split(",") else "")
    use = shutil.disk_usage(path)
    return "%d MB free of %d MB, %s" % (use.free >> 20, use.total >> 20, kind)


def _read_all(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _works(*command):
    """Does this run, without asking for anything?"""
    if not shutil.which(command[0]):
        return "missing"
    try:
        code = subprocess.call(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4)
    except subprocess.TimeoutExpired:
        return "does not answer"
    return "works" if code == 0 else "refused"


def _ffmpeg():
    import video
    if not video.ffmpeg():
        return "not installed"
    said = subprocess.check_output([video.ffmpeg(), "-version"], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6).decode("utf-8", "replace")
    return re.match(r"ffmpeg version ([\w.:+~-]{1,40})", said).group(1)


def _versions():
    import sdl                  # not at the top: the program for downloads in the background needs no screen
    return "%s, %s" % (platform.python_version(), sdl.about())


def _wifi():
    """Whether there is one, and how strong. No names and no addresses."""
    import phone
    rows = [line.split() for line in _read_all("/proc/net/wireless").splitlines()[2:]] if os.path.exists("/proc/net/wireless") else []
    return ("connected" if phone.own_address() else "not connected") + "".join(", signal %s, %s dBm" % (row[2].strip("."), row[3].strip(".")) for row in rows if len(row) > 3)


def console(roots):
    """[(what, how it is)]"""
    return [(name, _try(ask)) for name, ask in (
        ("Browser", lambda: update.current() or "from the source code"),
        ("Console", _model),
        ("System", _system),
        ("Kernel", lambda: "%s, %s, %d cores" % (os.uname().release, os.uname().machine, os.cpu_count())),
        ("Python, SDL", _versions),
        ("Memory", _memory),
        ("Programs", _programs),
        ("Running for", lambda: "%d min, the console for %d min" % ((time.monotonic() - BEGAN) // 60, float(_read("/proc/uptime").split()[0]) // 60)),
        ("Clock", lambda: time.strftime("%Y-%m-%d %H:%M")),
        ("Wi-Fi", _wifi),
        ("System card", lambda: _card("/")),
        ("Games card", lambda: "; ".join(_card(os.path.realpath(root)) for root in roots)),
        ("ffmpeg", _ffmpeg),
        ("Started by", _started_by),
        ("Games menu", _games_menu),
        ("sudo", lambda: _works("sudo", "-n", "true") if os.geteuid() else "not needed"),
        ("systemd-run", lambda: _works("systemd-run", "--version")))]


BEGAN = time.monotonic()


# ---------------------------------------------------------------- the report
def make(about, words, address, roots, state, folder, names=()):
    """The text. about: what the reader chose. words, address: what they typed or added, maybe nothing. state: [(what, how it is)]"""
    site = (urllib.parse.urlsplit(address).hostname or "") if address else ""
    rows = [("About", about)] + [("In their words", words)] * bool(words) + [("Website", address)] * bool(address)
    out = ["EddieKBrowser problem report", ""] + ["%s: %s" % row for row in rows] + ["", "== The console"]
    out += ["%s: %s" % row for row in console(roots)] + ["", "== The browser"] + ["%s: %s" % row for row in state]
    for title, file in (("This run", "log.txt"), ("The run before", "log-before.txt"), ("Downloads in the background", "log-downloads.txt")):
        path = os.environ.get("BROWSER_LOG") if file == "log.txt" and os.environ.get("BROWSER_LOG") else os.path.join(folder, file)
        text = tail(path, site=site, names=names)
        out += ["", "== " + title, text or "(nothing)"]
    return "\n".join(out) + "\n"


def shelf(folder):
    """Names of the reports on the card, newest first."""
    try:
        return sorted((n for n in os.listdir(folder) if NAME.match(n)), reverse=True)
    except OSError:
        return []


def save(folder, text):
    """Returns its name. Raises OSError if the card does not take it."""
    os.makedirs(folder, exist_ok=True)
    name = time.strftime("problem-%Y%m%d-%H%M%S.txt")
    update._write(os.path.join(folder, name), text.encode("utf-8", "replace"))
    for old in shelf(folder)[KEPT:]:
        drop(folder, old)
    return name


def drop(folder, name):
    try:
        if NAME.match(name):
            os.remove(os.path.join(folder, name))
    except OSError:
        pass


def read(folder, name):
    if not NAME.match(name):
        return None
    try:
        with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as fh:
            return fh.read(200000)
    except OSError:
        return None
