# Development

## Run it on a PC

You need Linux, Python 3.7 or newer and SDL2:

```bash
sudo apt install libsdl2-2.0-0 libsdl2-ttf-2.0-0 libsdl2-image-2.0-0
make run
```

The helpers for JavaScript and CSS are not in git. `make run` uses them if they are
there, and shows simple text pages if not. Build them once with `make build` (needs
`git`, `curl`, `npm` and Python with `pip`; takes a few minutes). It covers your PC and
the console, with no other toolchain needed.

Keys: arrows, Enter (A), Esc (B), F1 (Start), F2 (Y), F3 (X), F4 (Select), Page Up/Down, - and = (zoom).

## Commands

| | |
| --- | --- |
| `make build` | build the helpers into `app/` |
| `make test` | all tests, on an invisible screen (`make -j5 test` runs them side by side) |
| `make package` | the release zip, in `dist/` |
| `make run` | start the browser in a window |
| `scripts/check_catalog.py` | downloads every free game and compares it with its sum, before a release |
| `scripts/screenshot.py URL 8 out.png` | a screenshot at the console's resolution |

## How it fits together

```mermaid
flowchart LR
    B["browser.py<br>screens, menus, downloads"] --> N["net.py<br>requests, cookies, zips"]
    B --> L["downloads.py<br>downloads in the background"]
    L --> N
    B -.->|when it closes| Q["background.py<br>downloads while games run"]
    Q --> L
    N --- C["cache.py<br>files kept on the card"]
    B --> AC["archive.py<br>zip, 7z, rar, tar"]
    AC --> AB["games.py, ports.py<br>which folder a game or port belongs in"]
    AC <-->|pipe| AD["unpackhost (sandboxed)<br>libarchive"]
    B --> AE["history.py, icons.py<br>visited pages, their icons and pictures"]
    B --> AF["kept.py<br>pages to read offline"]
    B --> G["homebrew.py<br>free games"]
    B --> AG["apps.py<br>apps and ports"]
    B --> E["engine.py<br>rules for scripts"]
    B --> S["styled.py<br>CSS pages"]
    B --> P["page.py<br>simple text pages"]
    B --> A["reader.py<br>finds the article"]
    B --> I["frames.py<br>embedded pages in place"]
    B --> K["logins.py<br>cookies kept on the card"]
    B --> U["update.py<br>online updates"]
    B --> V["video.py<br>videos, through ffmpeg"]
    E --> O["sound.py<br>music in a page, through ffmpeg"]
    B --> M["listen.py<br>music of pages that were left,<br>radio, podcasts"]
    M --> O
    V --> H["hls.py<br>streams in pieces"]
    B --> T["tube.py<br>YouTube, through yt-dlp"]
    E --> X["live.py<br>embedded pages and workers,<br>each with a jshost"]
    E --> W["sockets.py<br>WebSocket, EventSource"]
    B --> Y["phone.py<br>the page for the phone"]
    Y --> Z["saves.py<br>finds saved games, puts them back"]
    B --> AA["report.py<br>the log, problem reports"]
    B --> F["memory.py<br>what to do when it runs short"]
    B --> D["sdl.py<br>SDL2 through ctypes"]
    E <-->|pipe| J["jshost (sandboxed)<br>QuickJS-ng + dom.bin"]
    S <-->|pipe| R["pagehost (sandboxed)<br>litehtml + FreeType"]
```

| | |
| --- | --- |
| `app/` | what goes on the card: Python, fonts, and the built helpers |
| `native/jshost/` | the JavaScript process and the DOM it offers to pages |
| `native/pagehost/` | the layout and painting process |
| `native/unpackhost/` | reads 7z and RAR files, locked in like the other two |
| `native/sandbox.h` | takes away the rights of these processes at start |
| `scripts/` | packaging, releasing, screenshots |
| `tests/` | see below |

Pages are painted in strips as you scroll, so memory use does not grow with page length.
If a helper is missing or fails, the browser carries on without it.

## Tests

| | |
| --- | --- |
| `test_core.py` | HTML parsing, network rules, downloads and going on with them, unzipping |
| `test_scripts.py` | JavaScript, DOM, same-origin policy, the sandbox |
| `test_render.py` | CSS layout and painting, the sandbox |
| `test_ui.py` | the whole app, driven with gamepad events, also while downloads run; `--simple` for the text view |
| `test_update.py` | online updates, power cuts and broken releases, against a made-up GitHub |
| `test_speed.py` | kept connections, files and compiled scripts kept on the card, order of the pictures |
| `test_tube.py` | YouTube's addresses, pages and films, with a stand-in for yt-dlp; never asks YouTube |
| `test_video.py` | moving pictures, videos, and installing ffmpeg with a made-up `apt-get`; plays only if ffmpeg is there |
| `test_sound.py` | `<audio>` and `new Audio()` as scripts see them, with a made-up speaker; only if ffmpeg is there |
| `test_places.py` | what scripts learn about sizes and scrolling, lists that load more, headers, bars and menus that stay, parts that scroll sideways, what the pointer is on and what changes under it, site icons |
| `test_frames.py` | embedded pages shown in place: which ones, that nothing in them gets out of its box, their styles and forms |
| `test_live.py` | embedded pages with scripts of their own, as "are you human" checks are: messages, ports, pressing, what they may not know; with a made-up check |
| `test_sockets.py` | WebSocket and EventSource against small servers, their limits, and what they may not reach |
| `test_pages.py` | finding words, the reading view, several open pages, opening them again after a restart, embedded pages, kept logins, scripts that never stop, the top of a long page first |
| `test_kept.py` | pages kept on the card and opened without a network, connections made before a link is pressed |
| `test_ports.py` | ports recognised in archives and as single files, installed, replaced, listed and deleted |
| `test_listen.py` | music that goes on after its page was left, radio stations and podcasts, against a stand-in for both directories; only if ffmpeg is there |
| `test_games.py` | unpacking, finding the console a game is for, playlists, moving and renaming with the saves |
| `test_homebrew.py` | the page "Free games": its list, installing with one press, files that are not what was promised |
| `test_apps.py` | the page "Apps and ports": its list, installing after one question, also in the background, files that are not what was promised |
| `test_background.py` | downloads that go on while the browser is closed: handed over, slowed down by a made-up game, taken back |
| `test_uploads.py` | files sent by forms and by scripts, and what a page may not get at |
| `test_phone.py` | the page for the phone: files in pieces over a bad connection, which saves are found and where they go back to, and what it must refuse |
| `test_report.py` | problem reports and what may not be in them, a full card, little memory, damaged settings, wifi that comes back |
| `test_follow.py` | the list of links and fields after a script's change: reading on from the middle must give what reading everything gives |
| `test_changes.py` | pages that scripts change: random changes must give the same places and pixels as a new page |
| `test_install.sh` | the installers, against a made-up card |

They use local servers only, never the internet.

## Releasing

1. Set the number in `VERSION` and describe the changes in `CHANGELOG.md`.
2. Commit and push to `main`. Once all tests passed there, GitHub publishes the new version by itself.

**Every new version gets a GitHub release.** A version that is only pushed never reaches the consoles.

`scripts/release.sh` publishes from your computer instead, at once and without waiting for the tests on
GitHub, so run `make test` first. The installers and the browser's own updates always take the
latest release, so installed copies offer it within a day. The first lines of the changelog
entry are shown to users there.

Keep `app/update.py` and `app/start.py` careful: they run first at every start, and a mistake in
them can only be repaired from a computer. `start.py` also keeps the app compiled, in
`compiled.bin`. That file is only used if it is whole and belongs to exactly the sources that are
there, so it never has to be deleted by hand.
