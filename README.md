<p align="center">
  <img src="docs/images/hero.png" alt="EddieKBrowser, an open source web browser for the R36S. Drawing of a handheld with a real screenshot of the browser on its screen." width="100%">
</p>

<h1 align="center">EddieKBrowser</h1>
<h3 align="center">The open source web browser for the R36S and other ArkOS and dArkOS handhelds</h3>

<p align="center">
  Browse the web, watch YouTube and download homebrew games on your R36S, straight from the couch.<br>
  One command puts it on your memory card. No new system image, nothing to compile, no account.
</p>

<p align="center">
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/releases/latest"><img src="https://img.shields.io/github/v/release/edvinaskilbauskas/r36s-web-browser?label=version&color=38b6ff" alt="Latest version"></a>
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/releases"><img src="https://img.shields.io/github/downloads/edvinaskilbauskas/r36s-web-browser/r36s-web-browser.zip?label=downloads&color=2ea44f" alt="Downloads of the browser, all versions together"></a>
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/actions/workflows/build.yml"><img src="https://github.com/edvinaskilbauskas/r36s-web-browser/actions/workflows/build.yml/badge.svg?branch=main" alt="Build and test"></a>
  <a href="https://github.com/edvinaskilbauskas/r36s-web-browser/stargazers"><img src="https://img.shields.io/github/stars/edvinaskilbauskas/r36s-web-browser?color=f6c428" alt="GitHub stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/edvinaskilbauskas/r36s-web-browser" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#buttons">Buttons</a> ·
  <a href="#what-works-and-what-does-not">What works</a> ·
  <a href="#questions-and-answers">Questions</a> ·
  <a href="docs/TROUBLESHOOTING.md">Troubleshooting</a>
</p>

<p align="center">
  <img src="docs/images/demo.gif" alt="Pointing at a website on the start page with the mouse pointer, opening it, scrolling, zooming, and the menu" width="480">
</p>

EddieKBrowser is a real web browser for a pocket-sized retro console. It shows websites with their own layout, fonts and
scripts, turns the left stick into a mouse, and knows which folder a downloaded game belongs in. The download is about 6 MB,
and it is built for 1 GB of memory.

## Features

**Real websites**

- **Full page layout:** colors, columns, flexbox, grid, website fonts and icons, through a real CSS engine
- **Modern JavaScript,** tested with React, Vue and jQuery. Charts drawn on a canvas show too
- **Dark websites,** for sites that have dark colors of their own
- **Zoom** from 50% to 200%, and up to six pages open at once

**Downloads that sort themselves**

- **Free games built in:** a page with 52 homebrew games for Game Boy, Game Boy Advance and NES, each on the card with one
  press. Their makers allow everybody to pass them on
- **Apps and ports:** a page with 21 programs for the Ports menu, for example book readers, music players, a paint program and games
  like OpenTTD and SuperTux. They are installed after one question. Links to PortMaster, themes, free books and more are there too
- **The right folder for each game:** a `.gbc` file offers `/roms/gbc`, and disc images are looked into to find their console
- **Zip, 7z, rar and tar files are unpacked** in the background while you go on browsing. Games on several discs get a playlist
- **Downloads go on while you play:** close the browser and start a game. They slow down for it, and unpacking waits until it ends
- **Unfinished downloads go on** after a restart, from where they stopped if the website allows it
- **Games on this card** moves, renames and deletes games together with their saves
- **Ports install too,** into the `ports` folder with everything they bring. The browser says when one needs PortMaster or files
  of the original game

**Your phone as a helper**

Choose **Start > Phone: files and saves** and scan the code. Nothing to install, and nothing goes over the internet.

- **Send files** of any size from the phone. Games find their folder, zips are unpacked, and if the Wi-Fi drops it goes on where it stopped
- **Back up saved games:** copy all of them to the phone as one zip, or those of a single game
- **Put them back** by sending the zip to the console, also to another one. It asks before it replaces a save, and keeps the older one
- **Bring saves from other emulators:** `Game.sav` of a phone emulator gets the name that RetroArch expects, for Game Boy, GBA, NES and SNES
- **Copy screenshots** from the console to the phone

**Music, radio, YouTube and video**

- **Music goes on while you browse:** start a song on a website and open other pages. The note in the bar at the top pauses it, and where
  the website allows it goes to the next song
- **Radio:** find stations from all over the world by name, country or kind of music, and keep your favorites
- **Podcasts:** search for them or type the address of a feed. Each episode goes on where you stopped
- **YouTube:** search with suggestions, channels, playlists, shorts and live broadcasts, full screen with sound. Follow channels without an
  account, keep videos for later, and go on where you stopped
- **MP4, WebM and HLS** videos and live streams on other websites

**Made for a handheld**

- **A mouse on your stick:** point with the left stick, scroll with the right one, zoom with L2 and R2. Or jump between links
  with the D-pad
- **Less typing:** scan a code with your phone and paste the address there (see below). The on-screen keyboard has suggestions, letters such
  as ą, é and ü, and one key for `.com` and other endings
- **Reading view:** just the article, in large letters. You can also search for words on a page
- **Offline pages:** keep a page on the card, with its pictures, and read it on the train without Wi-Fi
- **Back where you were:** open pages return after the browser was closed or the battery ran out
- **File uploads:** attach a screenshot or a save to a forum post, up to 20 MB

**Careful with you and your console**

- **No accounts and no telemetry.** Known ad and tracking scripts are skipped
- **Sandboxed:** page scripts and layout run in separate processes that can open no files and no connections
- **Problem reports stay with you:** **Start > Report a problem** writes a text file without addresses, names or logins. You read it and decide
  whether to pass it on
- **Certificates are always checked,** and cookies are forgotten on exit unless you choose to stay signed in. Only your answer to
  Google's cookie question is kept
- **Updates itself** over Wi-Fi, and goes back to the previous version if a new one does not start

## Screenshots

| | |
| :---: | :---: |
| <img src="docs/images/homebrew-hub.png" alt="Homebrew Hub, a website with free Game Boy games, in EddieKBrowser on the R36S screen size" width="400"><br>Homebrew Hub | <img src="docs/images/react.png" alt="The website of React, which is itself made with JavaScript" width="400"><br>React |
| <img src="docs/images/download.png" alt="Dialog that suggests saving a Game Boy Color game in /roms/gbc" width="400"><br>Downloads | <img src="docs/images/keyboard.png" alt="On-screen keyboard" width="400"><br>Keyboard |
| <img src="docs/images/start-page.png" alt="Start page with search, the last page to continue, pictures of recently visited sites, and free games" width="400"><br>Start page | <img src="docs/images/menu.png" alt="Menu with open pages, files and saves from the phone, history, downloads, radio and podcasts, free games, zoom and settings" width="400"><br>Menu |

<sub>Real captures of the app at the console's 640×480, taken on a PC with <a href="scripts/screenshot.py">this script</a>, which shows its test folder as <code>/roms</code>.</sub>

## Install

You need the console's memory card, a computer with a card reader, and Wi-Fi on the console.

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
| X | menu of the link under the pointer: open it in a new page, bookmark it; for a bookmark also rename, move to the front, remove; for a free game its license and website; for a video keep it for later or follow its channel; for a podcast episode download it |
| Select | skip past the site's menus |
| Start | menu: bookmarks, keep a page offline, find on this page, reading view, open pages, phone, history, downloads, radio and podcasts, free games, apps and ports, games on this card, zoom, settings, updates, report a problem, ... |
| Start + Select | exit |

While a video plays: A pauses, left and right jump 10 seconds, down and up a minute, Y goes back to the start, L1 and R1 go to the
previous and next video of a list, and B ends it.

## Works on

| Console | System | Status |
| --- | --- | --- |
| R36S | dArkOS | Runs, including page styling and online updates |
| Other RK3326 / RK3566 handhelds | ArkOS, dArkOS | Should work, untested |

It needs a 64-bit ARM system with Python 3.7 or newer (3.11 for YouTube) and SDL2, and Wi-Fi (built in or a USB adapter).
[Tell us how it runs on yours](https://github.com/edvinaskilbauskas/r36s-web-browser/issues/new?template=console.yml).

## What works and what does not

Good for reading, searching, wikis, forums, project pages and downloads. This is a small
browser on a small console, so some things are out of reach:

- Music, radio and podcasts end when you close the browser, so not while you play a game. One thing plays at a time
- Radio stations that only stream in pieces (HLS) are not listed
- Videos play full screen if they are MP4 or WebM files or HLS streams, best at 480p or less. The first video or song installs
  `ffmpeg` on the console, which needs Wi-Fi and 300 MB of free system space
- YouTube works through [yt-dlp](https://github.com/yt-dlp/yt-dlp), which the browser offers to download, with films up to
  360p. It needs a system with Python 3.11 or newer; the rest of the browser does not. **No** signing in, and no other streaming sites
- **No** browser games
- **No** big web apps such as Google Docs
- "Are you human" checks (Cloudflare Turnstile, hCaptcha, reCAPTCHA) show up and you complete them yourself. The browser says honestly what it is,
  so some sites may still turn it away. When Google asks for a check before it shows results, you can also search with another engine, if you like without asking each time
- GIF pictures move, and so do things that keep turning, blinking or bouncing, or that fade or slide in once. Very large ones, and animations
  of anything but place, turn, size and opacity, show how they end.
  Drawings on a canvas show, but not in 3D, and one that never rests is slowed down. Headers, bars at the bottom, menus beside the text and larger sticky sections stay on the screen,
  unless they would hide most of it

Known ad and tracking scripts are skipped, because they cost more time than most pages.
The settings can allow them, but ads themselves are never shown, so a site that insists on
them [may still complain](docs/TROUBLESHOOTING.md).

If a site is slow or looks wrong, switch **Page style** to simple text or turn **JavaScript**
off under **Start > Settings**. If something goes wrong, **Start > Report a problem** writes down what is needed to fix it. More in [troubleshooting](docs/TROUBLESHOOTING.md).

> [!NOTE]
> Only download games you own or that are free to share. Ports are programs,
> so only install those you trust.

## Questions and answers

**Is there a web browser for the R36S?**
Yes, this one. It runs as a port on dArkOS, next to your games, and leaves the system as it is.

**Does it work on ArkOS, or on other RK3326 and RK3566 handhelds?**
It should, but only the R36S with dArkOS has been tried so far. [Tell us](https://github.com/edvinaskilbauskas/r36s-web-browser/issues/new?template=console.yml)
if you try another one.

**Does the R36S have Wi-Fi?**
Many models have none built in, and need a USB Wi-Fi adapter in the OTG port.

**Can I watch YouTube on the R36S?**
Yes, up to 360p and without signing in. It needs two free programs, yt-dlp and ffmpeg, which the browser gets over Wi-Fi the
first time, and a system with Python 3.11 or newer. If yours is older, the browser says so.

**Do I need PortMaster?**
Not for the browser. Most ports that you download with it do, and the browser says so.

**Where do I get apps for the R36S?**
On the page **Apps and ports** in the browser. It installs 21 of them directly, and links to places with more.

**Is it free?**
Yes. It is open source under the MIT license, without ads of its own.

## Under the hood

Python and SDL2 for the app, [QuickJS-ng](https://github.com/quickjs-ng/quickjs) for
JavaScript, [litehtml](https://github.com/litehtml/litehtml) and
[FreeType](https://freetype.org) for pages. Scripts and layout run in separate processes
that can open no files and no connections. See [development](docs/DEVELOPMENT.md) for how it
fits together and how to run it on a PC, and [security](SECURITY.md) for the details.

## Contributing

Bug reports, fixes and results from other consoles are welcome: [how to help](CONTRIBUTING.md). What changed in each version is
in the [changelog](CHANGELOG.md). If you like the browser, a star helps other R36S owners find it.

## License

[MIT](LICENSE). Bundled projects and fonts keep [their own licenses](THIRD_PARTY.md).

This is an independent project, not affiliated with the makers of the R36S, ArkOS or dArkOS.
