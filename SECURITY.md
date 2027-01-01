# Security

Please report security problems privately, with **Report a vulnerability** under this
repository's **Security** tab, and not in a public issue. Only the latest release gets fixes.

## How the browser protects the console

- TLS certificates are always checked. There is no way to click past an error.
- Page scripts run in their own process (`jshost`), and layout and painting in another
  (`pagehost`). Both drop their rights at start: a seccomp filter leaves them no way
  to open files, start programs or use the network, and their memory is limited.
- The app makes requests on behalf of scripts. It applies the same-origin policy and
  refuses access from websites to devices in your home network. The same goes for WebSockets and server
  events: at most six per page, closed when you leave it.
- Fonts that websites bring along are unpacked and drawn inside `pagehost`, behind its lock. They are limited to
  600 KB each, and can be turned off.
- Videos and music are played by `ffmpeg`, which is **not** sandboxed: it reads the file from the network itself. Only for streams in pieces (HLS) does the browser fetch them, with its usual checks. It starts
  only when you press play (for music: not before you have pressed something on the page), is limited to web addresses, and has certificates checked. If the console has no
  `ffmpeg`, the browser installs it with `apt-get` as root, from the servers the system is set up with. It stops if
  that would replace or remove any other package.
- Updates come only from this repository's releases, over a checked connection, and have to
  match the release's checksum. They can write only the browser's own files. They are not
  signed separately, so they are as safe as this GitHub account.
- Cookies and site storage stay in memory and are gone on exit, except the answer to Google's cookie question. If you
  switch on **Start > Settings > Website logins**, they are kept in `ports/webbrowser/logins.json`, unencrypted. Anyone
  who has the card or uses the console can then use your accounts. Switching it off deletes the file.
- Style sheets, scripts and pictures are kept on the card (`ports/webbrowser/cache`), where
  servers allow it, and separately for each site. Pages themselves are not. Large scripts are
  also kept compiled: only for the site that used them, and run only in the same sandbox. These files show
  which sites were visited; **Start > Settings > Saved website files** deletes them or turns this off.
- The history (`ports/webbrowser/history.json`) holds visited addresses, how far they were read, and
  searches. It stays on the card, unencrypted. Suggestions while typing come only from it and your
  bookmarks, and nothing is sent while you type, except in the search field for YouTube (see below). The icons of visited sites are kept next to it, in `icons`; each was
  fetched from its own site. Small pictures of the last 60 pages are in `shots`, also of pages you were signed in to; letters
  are hardly readable on them. The addresses of the pages that are open are in `open.json`, to open them again after a restart. **Start > Settings > History** deletes all of these or turns them off.
- A page whose music goes on after you left it keeps its scripts running, in the same sandbox, until you stop the music, other music starts or it
  has been silent for 20 seconds (15 minutes after you paused it). **Start > Settings > Music of a website** turns this off.
- **Radio and podcasts** asks radio-browser.info for stations and Apple's podcast search for podcasts, with the words you typed and without cookies.
  Stations, feeds and episodes come from their own servers. Your stations and podcasts are in `ports/webbrowser/listen.json`, and with the history
  turned on also what you heard last and how far; deleting the history deletes that part.
- **YouTube:** while you type a search on its page, the letters go to Google, without cookies, and its suggestions come back.
  **Start > Settings > YouTube suggestions** turns this off. Searches, lists and videos are asked for by yt-dlp, without signing in. The channels you
  follow and the videos you kept for later are only in `ports/webbrowser/tube.json`, and with the history turned on also which videos you watched
  and how far; deleting the history deletes that part.
- Unfinished downloads are listed in `ports/webbrowser/downloads.json`, with their addresses and, if a form started them, what
  was sent with it, so that they can go on after a restart. An entry goes when its download is finished or deleted.
- Downloads that go on after the browser closed run in a program of their own (`background.py`), only until they are done. It gets the
  cookies of the open websites, since some downloads need them. They stay in memory, also when the browser opens again, and are then
  used for these downloads only. Only programs of the same user can talk to it.
- Problem reports (`ports/webbrowser/reports`, the newest 10) are only written when you choose **Start > Report a problem**, and never sent. They hold
  the console's model and system, free memory and space, the settings, and the logs. Addresses, names of websites, files and networks, and what websites
  write into the log are taken out first. That is done by rules, which can miss something, so read a report before you pass it on. The logs themselves
  (`log.txt`, `log-before.txt`, `log-downloads.txt`) stay on the card and do contain addresses.
- Embedded pages that show in place are fetched when the page opens, up to three. They get no cookies of other sites, their
  scripts never run, and those that forbid it or ask for a password are not shown in place.
- The exception are "are you human" checks of Cloudflare, hCaptcha and Google: their scripts run, each in a sandboxed process of its own, apart
  from the page around it. They get no cookies, and what they store is kept apart for each site and gone on exit. Nothing answers a check but you. Background scripts of
  pages (workers) run in such processes too. At most eight per page, which end with it.
- **Phone: files and saves** opens a small web page on the console, in your home network only, while it is open on the screen.
  Its address holds a random word that only the code shows. Whoever has that address can, during this time:
  - send files. They go into `downloads`, and from there games go where downloaded games go. Nothing that is there is replaced without a
    question on the console, and ports are only installed after one. Scripts and programs are never started
  - put saved games back. Only files that are saved games are written, and only into folders of games
  - copy saved games, and the 30 newest pictures next to games, the saves that were replaced earlier, and problem reports. No other files of the card can be read
  - send one text of up to 4000 letters, which is then treated as if you had typed it

  The connection is not encrypted, so others in the same network could read along, and with that learn the address. Use it in a network that you trust.

This is a hobby project that has not been audited. Do not use it for banking or for
accounts that matter to you.
