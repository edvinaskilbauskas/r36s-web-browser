"""Ports: programs that start from the Ports menu, each a script next to a folder with what it needs.

Finds out whether a packed file holds one, where its files go, and what PortMaster's
port.json says about it. Nothing here touches the screen.
"""

import json
import os
import re
import unicodedata

import net

# Not ports, or not ours to change.
OURS = {"webbrowser", "eddiekbrowser.sh", "web browser.sh"}
MASTER = {"portmaster", "portmaster.sh"}
ASIDE = {"images", "videos", "manuals", "autoinstall", "gamelist.xml", "gamelist.xml.old", "__macosx"}
SPEAKS = re.compile(rb"PORTMASTER|controlfolder|gptokeyb|[/\"']ports/", re.I)
LEADS = re.compile(r"""ports/+([^\s"'$/;&|*]+)""")


def safe(name):
    """Like net.safe_name, but a leading dot stays: programs look for such names."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*\\/]', "_", unicodedata.normalize("NFC", name)).rstrip(" .")
    if not name or len(name.encode("utf-8")) > 240:
        raise net.FetchError("There are names in it that this card cannot have.")
    return name


def split(name):
    return tuple(p for p in name.replace("\\", "/").split("/") if p not in ("", ".", ".."))


def find(names):
    """Where in a packed file a port is: (folders around it, its scripts, its own folders). None if there is none."""
    paths = [split(n) for n in names]
    paths = [p for p in paths if p and p[0].lower() != "__macosx" and not p[-1].startswith("._")]
    for around in sorted({p[:-1] for p in paths if p[-1].lower().endswith(".sh")}, key=lambda a: (len(a), a)):
        inside = [p[len(around):] for p in paths if p[:len(around)] == around]
        scripts = [p[0] for p in inside if len(p) == 1 and p[0].lower().endswith(".sh")]
        folders = sorted({p[0] for p in inside if len(p) > 1 and p[0].lower() not in ASIDE})
        if folders:
            return around, scripts, folders
    return None


def certain(found, names, script):
    """Is it really a port, and not a program for some other computer? script: how its first one begins."""
    around, _, folders = found
    paths = {split(n) for n in names}
    return any(around + (f, "port.json") in paths for f in folders) or around + ("port.json",) in paths or bool(SPEAKS.search(script))


def plan(names):
    """Where each file goes, below the ports folder; None for what is left out."""
    found = find(names)
    if not found:
        raise net.FetchError("There is no port in it.")
    around, scripts, folders = found
    for name in scripts + folders:
        if name.lower() in OURS:
            raise net.FetchError("This is EddieKBrowser itself. It gets its new versions under Start > Updates.")
        if name.lower() in MASTER:
            raise net.FetchError("PortMaster has an installer of its own. Nothing was changed.")
    taken, out = {split(n)[len(around):] for n in names}, []
    for name in names:
        path = split(name)
        path = path[len(around):] if path[:len(around)] == around and not (path and path[-1].startswith("._")) else ()
        if len(path) == 1 and path[0] not in scripts:           # a leaflet next to them: into the port's folder
            path = (folders[0],) + path if len(folders) == 1 and (folders[0],) + path not in taken else ()
        out.append([safe(p) for p in path] if path and path[0].lower() not in ASIDE else None)
    return out


def as_is(names):
    """The same for files that somebody adds to a port: they keep their folders."""
    return [None if "__MACOSX" in split(n) or not split(n) or split(n)[-1].startswith("._") else [safe(p) for p in split(n)] for n in names]


def folders(empty, names, how):
    """Where the folders of a packed file go. Those of files are made anyway, but some are empty."""
    around, _, mine = find(names) if how == "port" else ((), (), None)
    out = []
    for name in empty:
        path = split(name)
        if path[:len(around)] == around and len(path) > len(around) and "__MACOSX" not in path:
            path = path[len(around):]
            if mine is None or path[0] in mine:
                out.append([safe(p) for p in path])
    return out


def runnable(path):
    """Scripts and programs have to be marked as such, on cards where that counts."""
    try:
        with open(path, "rb") as fh:
            if path.lower().endswith(".sh") or fh.read(4) == b"\x7fELF":
                os.chmod(path, 0o755)
    except OSError:
        pass


# ---------------------------------------------------------------- those that are there
def folder_of(script):
    """The folder next to a script that belongs to it, or None."""
    try:
        with open(script, "rb") as fh:
            text = fh.read(200000).decode("utf-8", "replace")
    except OSError:
        return None
    here = os.path.dirname(script)
    for name in LEADS.findall(text):
        if name.lower() not in MASTER | OURS | ASIDE | {".", ".."} and os.path.isdir(os.path.join(here, name)):
            return os.path.join(here, name)
    return None


def about(folder):
    """What port.json says: a dict, maybe an empty one."""
    try:
        with open(os.path.join(folder or "", "port.json"), encoding="utf-8") as fh:
            attr = json.loads(fh.read(200000)).get("attr")
        return attr if isinstance(attr, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def installed(ports):
    """[(title, script, folder or None)], without this browser and PortMaster."""
    try:
        names = os.listdir(ports)
    except OSError:
        return []
    return sorted(((n[:-3], os.path.join(ports, n), folder_of(os.path.join(ports, n))) for n in names
                   if n.lower().endswith(".sh") and not n.startswith(".") and n.lower() not in OURS | MASTER), key=lambda p: p[0].lower())


def master(ports):
    """PortMaster's folder, or None."""
    places = [os.environ["BROWSER_PORTMASTER"]] if "BROWSER_PORTMASTER" in os.environ else [
        "/opt/system/Tools/PortMaster", "/opt/tools/PortMaster", os.path.expanduser("~/.local/share/PortMaster"), os.path.join(ports, "PortMaster")]
    return next((p for p in places if os.path.isdir(p)), None)


def needs(script, folder):
    """What the reader has to know or do before it starts: a text, maybe an empty one."""
    ports, attr, out = os.path.dirname(script), about(folder), []
    names = attr.get("runtime") or []
    names = [os.path.basename(str(n)) for n in ([names] if isinstance(names, str) else names if isinstance(names, list) else [])]
    try:
        with open(script, "rb") as fh:
            uses = bool(re.search(rb"PortMaster|controlfolder", fh.read(200000)))
    except OSError:
        uses = False
    home = master(ports)
    if (uses or names) and not home:
        out.append("It needs PortMaster, which is not on this console.")
    elif names:
        missing = [n for n in names if not any(os.path.exists(os.path.join(home, "libs", f)) for f in (n, n + ".squashfs"))]
        if missing:
            out.append("It needs %s. PortMaster usually gets that at the first start, so have Wi-Fi on." % ", ".join(missing[:3]))
    arch = attr.get("arch")
    if isinstance(arch, list) and arch and not {"aarch64", "armhf"} & set(map(str, arch)):
        out.append("It is made for another kind of processor (%s)." % ", ".join(map(str, arch[:3])))
    if attr.get("rtr") is False:
        out.append("It needs files of the original game.")
    text = " ".join(str(attr.get("inst") or attr.get("inst_md") or "").split())
    if text and not re.match(r"ready to run\W*$", text, re.I):
        out.append(text if len(text) <= 420 else text[:419].rstrip() + "\u2026")
    return "\n".join(out)


def belongings(script, ports):
    """What goes when a port is deleted: its script, and its folder unless another one uses that too."""
    folder = folder_of(script)
    shared = any(p[2] == folder and p[1] != script for p in installed(ports))
    return [script] + ([folder] if folder and not shared else [])
