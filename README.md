<p align="center">
  <img src="docs/images/hero.png" alt="EddieKBrowser, an open source web browser for the R36S. Drawing of a handheld with a real screenshot of the browser on its screen." width="100%">
</p>

<h1 align="center">EddieKBrowser</h1>
<h3 align="center">Open Source Web Browser for R36S</h3>

<p align="center">
  Browse the web and download homebrew games on your R36S, straight from the couch.<br>
  Made for dArkOS and ArkOS. No new system image, nothing to compile: it installs onto your memory card with one command.
</p>

<p align="center">
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/releases/latest"><img src="https://img.shields.io/github/v/release/edvinaskilbauskas/r36s-web-browser?label=download&color=38b6ff" alt="Latest release"></a>
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/actions/workflows/build.yml"><img src="https://github.com/edvinaskilbauskas/r36s-web-browser/actions/workflows/build.yml/badge.svg?branch=main" alt="Build and test"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/edvinaskilbauskas/r36s-web-browser" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#buttons">Buttons</a> ·
  <a href="#what-works-and-what-does-not">What works</a> ·
  <a href="docs/TROUBLESHOOTING.md">Troubleshooting</a> ·
  <a href="docs/DEVELOPMENT.md">Development</a>
</p>

<p align="center">
  <img src="docs/images/demo.gif" alt="Pointing at a bookmark with the mouse pointer, opening it, scrolling, zooming, and the menu" width="480">
</p>

## Why you may like it

- **Pages look like pages.** Colors, columns, flexbox, grid and icons, through a real CSS engine.
- **JavaScript included.** Modern scripts run, tested with React, Vue and jQuery. Charts drawn on a canvas show too.
- **Downloads go where they belong.** A `.gbc` file offers `/roms/gbc`. Zip, 7z, rar and tar files are unpacked while you go on browsing, and
  discs are looked into to find their console. Several discs get a playlist. **Games on this card** moves, renames and
  deletes games together with their saves. Unfinished downloads go on after a restart
- **Installs ports.** A downloaded port goes into the `ports` folder with everything it brings, and can be deleted again. The browser says
  when it needs PortMaster or files of the original game
- **Sends files.** Attach a screenshot or a save to a post in a forum, up to 20 MB
- **A mouse on your stick.** Point and click with the left stick, scroll with the right one,
  zoom with L2 and R2. Or jump between links with the D-pad.
- **Less typing.** Scan a code with your phone and paste the address there. Or type on the console, with suggestions, letters such as
  ą, é and ü, and one key for `.com` and other endings.
- **Made for reading.** The reading view shows just the article, in large letters. Find words on a page, and keep
  several pages open. They come back after the browser was closed or the battery ran out.
- **Works on the train.** Keep a page on the card, with its pictures, and read it without Wi-Fi.
- **Light.** A 5 MB download, built for 1 GB of memory. Websites show their full layout, long pages are painted as you scroll,
  and sites you visited before open faster.
- **Updates itself.** New versions install from inside the browser, over Wi-Fi.
- **Careful.** Certificates are always checked, page scripts are sandboxed, and cookies
  are forgotten on exit, except your answer to Google's cookie question, unless you choose to stay signed in. Saved website files can be deleted or turned off in the settings. No accounts, no telemetry.

## Screenshots

| | |
| :---: | :---: |
| <img src="docs/images/wikipedia.png" alt="Wikipedia article about the Game Boy" width="400"><br>Wikipedia | <img src="docs/images/github.png" alt="A GitHub project page" width="400"><br>GitHub |
| <img src="docs/images/download.png" alt="Dialog that suggests saving a Game Boy Color game in /roms/gbc" width="400"><br>Downloads | <img src="docs/images/keyboard.png" alt="On-screen keyboard" width="400"><br>Keyboard |
| <img src="docs/images/start-page.png" alt="Start page with search, the last page to continue, and pictures of recently visited sites" width="400"><br>Start page | <img src="docs/images/menu.png" alt="Menu with bookmarks, history, downloads, zoom, settings and updates" width="400"><br>Menu |

<sub>Real captures of the app at the console's 640×480, taken on a PC with <a href="scripts/screenshot.py">this script</a>, which shows its test folder as <code>/roms</code>.</sub>

## Install

Put the console's memory card in your computer. If the card is new, start the console
with it once first. Then:

**Windows** (in PowerShell)

```powershell
irm https://raw.githubusercontent.com/edvinaskilbauskas/r36s-web-browser/main/install.ps1 | iex
```

**macOS and Linux** (in a terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/edvinaskilbauskas/r36s-web-browser/main/install.sh | bash
```

The macOS side has not been tried on a real Mac yet. If it gives trouble, unpack the zip below by hand.

The installer finds the card, asks before it writes, and checks every file afterwards.
Your games, saves and other ports are not touched. You can read it first:
[install.sh](install.sh), [install.ps1](install.ps1).

**Without a script:** unpack
[`r36s-web-browser.zip`](https://github.com/edvinaskilbauskas/r36s-web-browser/releases/latest/download/r36s-web-browser.zip)
onto the drive called **EASYROMS**, so that its `ports` and `tools` folders merge with yours.

Then, on the console:

1. Eject the card on the computer and put it back in the console.
2. Connect under **Options > Wifi**.
3. Open **Ports > EddieKBrowser**.

If you unpacked the zip by hand, it is called **Web Browser** at first, as before version 0.13.0. It takes its new name once it ran.

The [step by step guide](docs/INSTALL.md) has more detail, and covers removing it.

## Updates

You need the computer only once. When a new version is out, the start page says so: select
it, and the browser downloads it from GitHub, checks it and restarts. Bookmarks, history and settings
stay. You can also look yourself, under **Start > Updates**.

A power cut during an update does no harm, and if a new version does not start, the
previous one comes back the next time you open the browser.

About once a day the browser asks GitHub for the newest version number. It sends nothing
about you or your console, and you can turn it off under **Start > Updates**.

## Buttons

| Button | Action |
| --- | --- |
| Left stick | mouse pointer, also for the bar at the top, menus and the keyboard; push it against the edge to scroll |
| Right stick | scroll; to the side in wide tables, code and rows of pictures |
| D-pad | jump between links, scroll; up from the top of a page to the bar, left and right in it, down again to the page |
| A, left stick click | open, press, type into a field |
| L1 / R1 | page up / down |
| L2 / R2 | zoom out / in |
| Right stick click | top or end of the page |
| B | back, cancel; on the start page: close the browser |
| Y | type an address or search words |
| X | menu of the link under the pointer: open it in a new page, bookmark it; for a bookmark also rename, move to the front, remove |
| Select | skip past the site's menus |
| Start | menu: bookmarks, keep a page offline, find on this page, reading view, open pages, send from phone, history, downloads, games on this card, zoom, settings, updates, ... |
| Start + Select | exit |

## Works on

| Console | System | Status |
| --- | --- | --- |
| R36S | dArkOS | Runs, including page styling and online updates |
| Other RK3326 / RK3566 handhelds | ArkOS, dArkOS | Should work, untested |

It needs a 64-bit ARM system with Python 3.7 or newer and SDL2, and Wi-Fi (built in or a USB adapter).
[Tell us how it runs on yours](https://github.com/edvinaskilbauskas/r36s-web-browser/issues/new?template=console.yml).

## What works and what does not

Good for reading, searching, wikis, forums, project pages and downloads. This is a small
browser on a small console, so some things are out of reach:

- Videos play full screen if they are MP4 or WebM files or HLS streams, best at 480p or less. The first one installs
  `ffmpeg` on the console, which needs Wi-Fi and 300 MB of free system space. YouTube works through [yt-dlp](https://github.com/yt-dlp/yt-dlp), which the browser offers to download: search, channels, playlists
  and films up to 360p. **No** signing in, and no other streaming sites
- **No** browser games or file uploads
- **No** big web apps such as Google Docs
- **No** "are you human" checks (Cloudflare, reCAPTCHA), so sites behind them stay closed. Google
  often asks for such a check before it shows results; the browser then searches with another engine, if you like without asking each time
- GIF pictures move, and so do small things that keep turning, blinking or bouncing. Other animations show how they end.
  Drawings on a canvas show, but not in 3D, and one that never rests is slowed down. Small headers, bars at the bottom and menus beside the text stay on the screen; larger parts that would stick to it scroll along

Known ad and tracking scripts are skipped, because they cost more time than most pages.
The settings can allow them, but ads themselves are never shown, so a site that insists on
them [may still complain](docs/TROUBLESHOOTING.md).

If a site is slow or looks wrong, switch **Page style** to simple text or turn **JavaScript**
off under **Start > Settings**. More in [troubleshooting](docs/TROUBLESHOOTING.md).

> [!NOTE]
> Only download games you own or that are free to share. Ports are programs,
> so only install those you trust.

## Under the hood

Python and SDL2 for the app, [QuickJS-ng](https://github.com/quickjs-ng/quickjs) for
JavaScript, [litehtml](https://github.com/litehtml/litehtml) and
[FreeType](https://freetype.org) for pages. Scripts and layout run in separate processes
that can open no files and no connections. See [development](docs/DEVELOPMENT.md) for how it
fits together and how to run it on a PC, and [security](SECURITY.md) for the details.

Contributions are welcome: [how to help](CONTRIBUTING.md).

## License

[MIT](LICENSE). Bundled projects and fonts keep [their own licenses](THIRD_PARTY.md).

This is an independent project, not affiliated with the makers of the R36S, ArkOS or dArkOS.
