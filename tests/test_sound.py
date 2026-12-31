#!/usr/bin/env python3
"""Sound in a page: <audio> and new Audio(), as page scripts see them, against a small server.

Needs the built helpers and ffmpeg; nothing is heard. Run: python3 tests/test_sound.py
"""

import base64
import http.server
import io
import os
import struct
import sys
import threading
import time
import wave

os.environ["SDL_AUDIODRIVER"] = "dummy"         # takes sound as fast as a real speaker
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "app"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import engine  # noqa: E402
import sdl  # noqa: E402
import video  # noqa: E402
from test_scripts import Tab  # noqa: E402

FAILS, ASKED = [], []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def song(seconds):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", (i % 40) * 400 - 8000) for i in range(int(8000 * seconds))))
    return out.getvalue()


SONGS = {"/short.wav": song(1.2), "/long.wav": song(30), "/not.mp3": b"<html>no</html>" * 50,
         "/list.m3u8": b"#EXTM3U\n#EXTINF:5,\nshort.wav\n#EXT-X-ENDLIST\n", "/list.mp3": b"#EXTM3U\n#EXTINF:5,\nshort.wav\n#EXT-X-ENDLIST\n"}


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        ASKED.append(self.path)
        data, start = SONGS.get(self.path), 0
        if data is None:
            self.send_error(404)
            return
        wanted = self.headers.get("Range")
        if wanted:
            start = int(wanted[6:].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
        else:
            self.send_response(200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        try:
            self.wfile.write(data[start:])
        except OSError:
            pass


# Writes down every event; the buttons do one thing each.
PAGE = """<p id=o>-</p><p id=n>-</p><script>
const seen=[], a=new Audio(), show=()=>{o.textContent='events: '+seen.join(' ')};
for(const t of 'loadedmetadata play playing pause ended error seeked volumechange emptied'.split(' '))a.addEventListener(t,()=>{seen.push(t);show()});
const say=v=>{n.textContent='said: '+v};
</script>%s"""


def button(name, code):
    return "<button id=%s onclick=\"%s\">%s</button>" % (name, code.replace('"', "&quot;"), name)


def main():
    if not video.ffmpeg():
        print("SKIP  no ffmpeg")
        return
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d" % httpd.server_address[1]
    press = lambda tab, name: tab.act("click", lambda t: getattr(t, "id", "") == name or getattr(t, "value", "") == name)

    def waits(tab, name, words, limit=8):
        tab.wait(lambda: all(w in tab.text() for w in words), limit)
        check(name, all(w in tab.text() for w in words), tab.text()[:400])

    tab = Tab(here + "/", PAGE % (
        button("short", "a.src='/short.wav';a.play().then(()=>say('resolved '+a.paused+' '+a.duration.toFixed(1)))")
        + button("long", "a.src='/long.wav';a.play()") + button("pause", "a.pause();say('at '+(a.currentTime>0.2&&a.currentTime<5)+' '+a.paused)")
        + button("seek", "a.currentTime=20;a.play().then(()=>setTimeout(()=>say('now '+Math.floor(a.currentTime)),700))")
        + button("quiet", "a.volume=0.3;say(a.volume)") + button("bad", "a.src='/not.mp3';a.play().catch(e=>say(e.name))")
        + button("sly", "a.src='/list.mp3';a.play().catch(e=>say('list '+e.name))")
        + button("blob", "a.src=URL.createObjectURL(new Blob([Uint8Array.from(atob('%s'),c=>c.charCodeAt(0))],{type:'audio/wav'}));a.play().then(()=>say('blob '+a.duration.toFixed(1)))" % base64.b64encode(song(0.6)).decode())
        + "<script>a.src='/short.wav';a.play().catch(e=>say(e.name))</script>"))
    waits(tab, "nothing plays before the reader pressed something", ["said: NotAllowedError"])
    tab.settle(1)
    check("... nor is its sound looked at", "/short.wav" not in ASKED, ASKED)
    press(tab, "quiet")
    waits(tab, "then the length is known", ["loadedmetadata"])
    press(tab, "short")
    waits(tab, "a sound plays to its end", ["said: resolved false 1.2", "emptied play loadedmetadata playing pause ended"])
    press(tab, "long")
    tab.settle(1.2)
    press(tab, "pause")
    waits(tab, "pause", ["said: at true true"])
    check("the speaker is given back in a pause", not any(s.speaker for s in tab.eng.sounds.all.values()))
    press(tab, "quiet")
    waits(tab, "volume", ["said: 0.3", "volumechange"])
    press(tab, "seek")
    waits(tab, "going to a place", ["said: now 20", "seeked"])
    tab.eng.sounds.hush()
    tab.settle()
    check("a video takes the speaker", not any(s.speaker or s.wanted for s in tab.eng.sounds.all.values()) and tab.text().split(" said")[0].endswith("pause"), tab.text())
    press(tab, "bad")
    waits(tab, "not a sound", ["said: NotSupportedError", "error"])
    ASKED.clear()
    press(tab, "sly")
    waits(tab, "a playlist cannot name other addresses", ["said: list NotSupportedError"])
    check("... and none was asked for", "/short.wav" not in ASKED, ASKED)
    press(tab, "blob")
    waits(tab, "a sound the page made itself", ["said: blob 0.6"])
    files = [s.where for s in tab.eng.sounds.all.values() if s.own]
    flows = [s.flow for s in tab.eng.sounds.all.values() if s.flow]
    tab.eng.stop()
    time.sleep(0.3)
    check("nothing is left after the page", files and not any(map(os.path.exists, files)) and all(f.proc.poll() is not None for f in flows), files)

    # What React does: the attribute, and an element that stands in the page.
    tab = Tab(here + "/", "<audio id=a controls></audio><p id=o>-</p><button onclick=\"a.setAttribute('src','/long.wav')\">set</button><script>a.addEventListener('loadedmetadata',()=>{o.textContent='length '+a.duration})</script>")
    press(tab, "set")
    waits(tab, "an address set as an attribute", ["length 30"])
    labels = lambda: [i[1].value for i in tab.page.items if i[0] == "field"]
    check("a button for <audio controls>", any("Play (0:30)" in x for x in labels()), labels())
    tab.act("click", lambda t: "Play (" in (getattr(t, "value", "") or ""))
    tab.wait(lambda: any("Pause" in x for x in labels()), 5)
    check("... which plays it", any("Pause" in x for x in labels()) and any(s.wanted for s in tab.eng.sounds.all.values()), labels())
    tab.eng.stop()

    # What a page may not reach.
    was, engine.private = engine.private, lambda url: "127.0.0.1" in url
    tab = Tab("https://example.com/", "<p id=o>-</p><button onclick=\"new Audio('https://127.0.0.1/x.mp3').play().catch(e=>{o.textContent='no: '+e.name})\">go</button>")
    press(tab, "go")
    waits(tab, "nothing from the home network", ["no: NotSupportedError"])
    check("http becomes https in a secure page", tab.eng.playable("http://example.com/a.mp3") == "https://example.com/a.mp3")
    tab.eng.stop()
    engine.private = was

    # Next.js wants document.currentScript in what a promise does right after a script.
    tab = Tab(here + "/", "<p id=o></p><script id=first>Promise.resolve().then(()=>{o.textContent='in: '+(document.currentScript&&document.currentScript.id)})</script>"
              "<p id=p></p><script>addEventListener('unhandledrejection',e=>{p.textContent='reason: '+e.reason.message});Promise.reject(new Error('nobody'));Promise.reject(1).catch(()=>{})</script>")
    waits(tab, "a script counts as running while its promises go on", ["in: first"])
    waits(tab, "a promise that failed is reported", ["reason: nobody"])
    tab.eng.stop()

    check("volume", struct.unpack("<2h", sdl.quieter(struct.pack("<2h", 10000, -10000), 0.5)) == (5000, -5000))
    print("\n%d failed" % len(FAILS) if FAILS else "\nall passed")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    main()
