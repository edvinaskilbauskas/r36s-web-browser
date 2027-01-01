"""Apps and ports for the page of that name: programs for the console that start from its Ports menu.

They come from the releases of PortMaster, the collection most systems for such consoles use, at a fixed
version of each: what was looked at is what everybody gets, and a file with another sum is thrown away. Only
those are here that run without files of a bought game. scripts/check_catalog.py looks whether all of them are
still there. PLACES are websites with more.
"""

import hashlib
import os

RELEASES = "https://github.com/PortsMaster/PortMaster-New/releases/download/"
ABOUT = "https://github.com/PortsMaster/PortMaster-New/tree/main/ports/"
KINDS = (("apps", "Apps"), ("games", "Games"))


class App:
    def __init__(self, kind, name, title, script, release, size, sum_, words):
        self.kind, self.name, self.title, self.script, self.size, self.sum, self.words = kind, name, title, script + ".sh", size, sum_, words
        self.file = name + ".zip"
        self.url, self.website = RELEASES + release + "/" + self.file, ABOUT + name


APPS = [App(*a) for a in (
    ("apps", "koreader", "KOReader", "KOReader", "2025-08-21_2306", 43795686,
     "63c48a44f4f93150997c1b4b327bab351b7a2b59e39859ad3b69b7d0e9ce62ec",
     "Reads books, PDFs and comics, with large letters and dictionaries."),
    ("apps", "mreader", "mReader", "mReader", "2026-08-21_2000", 4799450,
     "7cd230a2aa185f8445e8d5754de90383b30d567f48ef40520835ce17e2fad37d",
     "A small and quick reader for EPUB and text files. A book is included."),
    ("apps", "zimlite", "Zimlite", "Zimlite", "2026-10-12_0117", 9721458,
     "f4133fb2234e46abba4a95e9c78116afea24e17db427475db913aa0901ff867d",
     "Wikipedia and other reference works without internet, from files you put on the card."),
    ("apps", "audiofilus", "Audiofilus", "Audiofilus", "2026-10-30_1111", 23520893,
     "aa8d409e8b4ba90e941fcaf90f7287855be459bed46773903d757c0a9e5f31b8",
     "A music player that goes on while you play. Also internet radio, podcasts and Jellyfin."),
    ("apps", "songo5", "Songo #5", "Songo5", "2026-04-19_0213", 70993925,
     "1e2997a4df5cfdf79b136c519ea8e447244d5ebb4cf11a40c381035b38065d68",
     "A music player with a clean, fast interface, for all common formats."),
    ("apps", "gmu.music.player", "Gmu", "Gmu Music Player", "2024-11-28_0901", 1439314,
     "f251666b73ec5f417526d2a1e864bfefde522fca45cd865f7cc1d454341440c3",
     "A tiny music player that has been around for years."),
    ("apps", "moonlightnew", "Moonlight", "Moonlight New", "2024-07-02_1342", 13492057,
     "4ec931b976f77b46bcc0b2ba0cb923e95deb83286adf19ba14abbf7c83c7c27c",
     "Plays the games of your PC on this console, over Wi-Fi. The PC needs Sunshine."),
    ("apps", "retsend", "Retsend", "Retsend", "2026-10-21_2023", 8646144,
     "0382b4832a70b7342e4b844df21c17f71bb720b4df3b5304128988be92ff7838",
     "Sends files between this console, phones and PCs over Wi-Fi, as LocalSend does."),
    ("apps", "grafx2", "GrafX2", "Grafx2", "2024-12-27_1725", 4201214,
     "f37a51562e89c281797a4f8c8908fd25ba3b14732f03313047c4f9bdb3a667ad",
     "A paint program for pixel art, in the style of Deluxe Paint."),
    ("apps", "littlegptracker", "LittleGPTracker", "LittleGPTracker", "2025-12-24_0552", 909736,
     "fc8ba1b51757c1c455bbd50d4213ab0c467449497615d385a18fdfde73a9a049",
     "Make music: a tracker built for small consoles."),
    ("apps", "flipclock", "Flip Clock", "Flip Clock", "2026-05-24_0536", 151685,
     "b61d601733974d7724c8db1f5953fb773bc920e97dfa7ee7171bd095b72f14ed",
     "Turns the console into a clock with cards that flip."),
    ("games", "openttd", "OpenTTD", "OpenTTD", "2026-05-14_1654", 68230910,
     "80a518b61da3a6b7a1e03cf26fb21424a7290bb1e3c0674106b32360cd2214b3",
     "Build a transport company with trains, buses, ships and planes."),
    ("games", "supertux", "SuperTux", "SuperTux", "2025-10-04_1030", 186491394,
     "82ef6f3f823976bc62e2463cb0b68cb4ae51c932b13caaac9432518b6cd38771",
     "Jump and run through icy worlds with Tux the penguin."),
    ("games", "neverball", "Neverball", "Neverball", "2025-10-04_1030", 74786983,
     "b92de4878f981181efe0eca879c2a4b7f924db7c938aedce3f2e300df172376d",
     "Tilt the floor to roll a ball to the goal. Comes with a minigolf game."),
    ("games", "xmoto", "Xmoto", "Xmoto", "2025-03-03_0511", 41143043,
     "8bb05d674d6f6f6cca25f5b3331a60e2c4b66575629e02883ff4e9c454ad16f0",
     "Motocross where balance counts, over steep and strange ground."),
    ("games", "opentyrian", "OpenTyrian", "OpenTyrian", "2026-04-02_0757", 5374583,
     "41f93072587fc6ae0c2a5629061954c89d02f22ecdea930a0bda1961282e842e",
     "The classic shooter Tyrian, free and complete."),
    ("games", "openjazz", "OpenJazz", "OpenJazz", "2026-03-25_1003", 2825963,
     "1556a9945c5460930de3ef673c8f79a36aaaa6e421fde42dfe4a5579fed6e07e",
     "Jazz Jackrabbit, with the levels of its free version."),
    ("games", "pingus", "Pingus", "Pingus", "2024-11-10_1313", 15472339,
     "651cfd42dc4791b2d248acb7905fa3e6025ef56062ede6d07d124b1fb3ff1437",
     "Lead a horde of penguins to safety, as in Lemmings."),
    ("games", "classicube", "ClassiCube", "ClassiCube", "2024-08-16_1846", 2856225,
     "6f49815d1281f09f42cba3def4053df0b1872e70486ce53a96af1ff9a51efd9d",
     "Build with blocks, as in the first Minecraft."),
    ("games", "lbreakouthd", "LBreakoutHD", "LBreakoutHD", "2025-10-04_1030", 4689117,
     "33add8349d71961b3e7fb866f3f39964aeb4203465389c6f39365d682c1e2680",
     "Break bricks with a ball and a paddle."),
    ("games", "2048", "2048", "2048", "2026-04-12_1606", 83788,
     "d3412018523ec5e37c63b2a3f3564465edf474322704873e708757494aea124f",
     "Slide numbers together until they make 2048."),
)]

# (title, address, what is there)
PLACES = (
    ("PortMaster", "https://portmaster.games/", "More than 1,600 ports. Some need files of the original game, and say so"),
    ("R36S Store", "https://github.com/JostenSyon/r36s-store", "A small, new app store made for this console, by another hobbyist"),
    ("Themes", "https://github.com/Jetup13/Emulationstation-OGA-Theme-Gallery", "Other looks for the game menu, with pictures"),
    ("Books", "https://www.gutenberg.org/", "Project Gutenberg: free books for KOReader and mReader"),
    ("Wikipedia to take along", "https://download.kiwix.org/zim/wikipedia/", "Kiwix: files for Zimlite, from small to very large"),
)


def find(name):
    return next((a for a in APPS if a.name == name), None)


def ours(path):
    """The app that this packed file is, if it is exactly the one from here."""
    app = next((a for a in APPS if os.path.basename(path) == a.file), None)
    try:
        if not app or os.path.getsize(path) != app.size:
            return None
        total = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 18), b""):
                total.update(block)
    except OSError:
        return None
    return app if total.hexdigest() == app.sum else None
