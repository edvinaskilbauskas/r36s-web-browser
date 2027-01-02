# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## 0.42.0

Measured on a real R36S, with the games menu waiting in the background as it always does.

- Videos with sound are smooth: about 29 pictures a second are shown where it was 21. The time of the film only moved on 21 times a second, and the
  pictures in between were left out
- The first video after switching the console on opens several seconds sooner: the player is read from the card while you look at the page with the video
- Large websites with many nested boxes are laid out faster, GitHub's pages by about a fifth

## 0.41.0

- New main menu: **Start** fills the screen with everything at once, without scrolling. On top is what can be done with the page you are on, for example
  bookmark it, find words or read it later; below are tiles for all other places, and a line says what the chosen one does. Start closes it again
- The settings are in four groups: Look, General, Search and Privacy. L1 and R1 switch between them

## 0.40.0

- New: **Apps and ports**, on the start page and in the menu. 21 free programs for the console's Ports menu: readers for books and for Wikipedia
  without internet, music players, playing the games of your PC over Wi-Fi, a paint program, and games like OpenTTD and SuperTux. One
  question, then the browser downloads and installs them. They need PortMaster, and the browser says so if that is missing
- The same page links to places with more: PortMaster with its 1,600 ports, a small app store made for the R36S, themes, free books, and Wikipedia files
- Fixed: the buttons at the top of **Free games** that lead to each console could not be chosen

## 0.39.0

- YouTube is quicker: the helper that asks it stays ready for a few minutes instead of starting anew for every search and every video
- YouTube suggests words while you type a search on its page, so a few letters are enough. What you type there goes to Google for it;
  **Start > Settings > YouTube suggestions** turns it off
- Follow channels, without an account: their newest videos are on one page. Channels have their shorts, live videos, playlists and a search of their own
- Searches can be for videos, channels, playlists or what is live now, and lists say how old a video is
- Videos go on where you stopped, and lists show how far you watched. The first page of YouTube has what you began, your channels, and what you kept for later
- X on a video: keep it for later, follow its channel, or find similar ones
- While a video plays: up and down jump a minute, L1 and R1 go to the other videos of the list, Y goes back to the start. In playlists the next one
  begins by itself
- Shorts are as sharp as other videos
- Fixed: after using the D-pad, a page could change to the simple view with "Something went wrong"

## 0.38.0

Many more websites look and work as they do in other browsers. Popular building blocks for websites and about 25 sites were compared with Chrome.

- Fixed: pages that could not be scrolled past the first screen
- Fixed: links that lost their address when a page's scripts copied them, and sites made of components (for example microsoft.com) that stayed empty or
  showed only bare text
- Fixed: sites with a menu that waits beside the screen were shown as a tiny page for computers
- Fixed: missing icons on sites with Font Awesome 7 (for example PyPI), and icons that showed as words, such as "chevron_right"
- Fixed: program code that was squeezed onto a single line on many older sites
- Fixed: buttons that could not be seen because their colors are calculated, and words for screen readers that covered others
- Boxes, charts, menus, tables and input fields have the right size, so dashboards no longer run off the right edge. Round corners, backgrounds and
  drop-down lists are drawn as in other browsers
- Scripts get real sizes and colors, and events, lists, forms and templates behave as they do elsewhere: 672 things were compared one by one

## 0.37.0

- Music goes on when you leave its website: open other pages, and the next songs follow by themselves. A note in the bar at the top shows what
  plays. Press it, or Start, to pause, go to the next song or get back to the page. It can be turned off in the settings
- New: **Radio and podcasts**, on the start page and in the menu. Find stations by name, country or kind of music, and keep your favorites. Search
  for podcasts, or type the address of a feed; episodes go on where you stopped, and X on one downloads it
- The buttons for play, pause and the next song that websites give to browsers are used
- Fixed: live radio on a website did not go on after a longer pause

## 0.36.0

- New: **Start > Report a problem** writes down what went wrong, for whoever can fix it. Nothing is sent: you read it on the screen, and can copy it to
  your phone or delete it. Websites, files, logins and Wi-Fi names are left out, and the address of the page is only in it if you say so
- If the browser closed by itself, it says so at the next start
- Fixed: one very large picture could use up the console's memory and close the browser. Such pictures are left out now
- When memory runs short, pages in the background are let go first, then the scripts of the page. Before, the system could end the whole browser
- Fixed: bookmarks and settings could be lost when the console was switched off at the wrong moment
- Downloads that were interrupted, for example because the console slept, go on by themselves once the Wi-Fi is back
- **Phone: files and saves** shows a new code if the Wi-Fi comes back with another address, instead of one that no longer works
- Fixed: the browser did not start if the memory card was full or could not be written to

## 0.35.0

- Lists in a bar at the bottom of the screen scroll by themselves, with the D-pad and the right stick. For example the "Up next" list of a music
  player: before, only its first songs could be reached. Such a bar may now fill most of the screen
- Fixed: pages with many pictures could fetch and draw the same ones without end, which used the battery and kept changes from showing. Large pictures
  take less memory
- Fixed: on some websites made with React a page was there twice, one below the other, and its buttons did nothing. Others froze for many seconds
- Fixed: pages that ended in an error message or stayed empty, because they expect sound effects or WebAssembly to be known
- Fixed: words in search fields were out of sight or too high on some websites, and hints had the wrong color
- Fixed: buttons had frames that do not belong there, and some had too wide a box around them, as on google.com
- Fixed: an empty place for an advertisement stayed on the screen as a black bar. Small symbols such as the magnifying glass are drawn
- Websites look right sooner, when they show something else to browsers without scripts

## 0.34.0

- "Send from phone" is now "Phone: files and saves": scan the code and send files of any size from your phone, several at once. Games go into their folder by themselves, zips are unpacked, and if the Wi-Fi drops it goes on where it stopped
- Copy your saved games to the phone, all at once or game by game, and put them back later or on another console. It asks before it
  replaces a save, and the older one is kept
- Saves of emulators on the phone (.sav) work for Game Boy, GBA, NES and SNES: they get the name that is expected here
- Copy screenshots from the console to the phone. Pasting an address works as before

## 0.33.0

- "Are you human" checks of Cloudflare, hCaptcha and reCAPTCHA show up in the page, and you can complete them: press the box, choose the pictures.
  Some sites may still turn this browser away; if a check comes again and again, the browser says so
- When Google asks for its check before a search, you can now try it, or search elsewhere as before
- Websites can use background scripts (workers)
- Boxes to tick that a website draws itself can be pressed in many more places
- Fixed: what some websites show in closed components stayed invisible
- Fixed: after an update the old launcher stays in place even if the first start is cut off

## 0.32.0

- Downloads go on while you play: close the browser during a download and choose "Close, and go on in the background". Open it again to see
  how far it is under Start > Downloads. During a game downloads take at most 1 MB a second, and nothing is unpacked until the game ends.
  Wi-Fi has to stay on; while the console sleeps they pause. New games are listed once the game list is read again
- Files that came just before the browser closed or the power went are no longer missing in the list of downloads

## 0.31.0

- Music plays in websites, such as on eddiekmusic.lt, and goes on while you scroll and move around in the site. It needs `ffmpeg` like videos do,
  and the browser gets that the first time. Leaving the site ends it
- Fixed: many websites made with Next.js showed up, but nothing in them worked
- Sliders look like sliders and can be moved: press A on one, then left and right. That is also how to get to another place in a song
- Pictures that a website offers in several sizes are loaded in the one that fits this screen, which is faster
- Lists in a player at the bottom of the screen no longer cover its buttons

## 0.30.0

- Pages move: parts that fade or slide in once do so, and so does what a click, the pointer or a script changes. Larger things may keep moving too.
  "Moving pictures" in the settings switches all of it off
- Larger sticky sections stay on the screen, such as a picture beside its text or cards that cover each other. A menu beside the text
  that is longer than the screen stays with its end in sight
- Icons and drawings (SVG) look as they should: icons from a shared file, styles, masks, patterns and cut-outs
- Closer to other browsers in many places: letter and word spacing, gaps between blocks, rows and grids, scroll boxes, and pictures whose
  address comes from a variable
- Fixed: websites made with Svelte stayed empty, and a hidden frame could take the whole page to another address (react.dev)

## 0.29.0

- Free games: a new page, on the start page and in the menu, with 52 homebrew games for Game Boy, Game Boy Advance and NES. A puts one into
  its folder without further questions, X says more about it and opens its website. Only games are listed whose makers allow everybody to pass
  them on, and each file is compared with the one that was tried

## 0.28.1

- The project page on GitHub is rewritten: all features in one place, answers to common questions, new screenshots, and how
  often the browser was downloaded. The browser itself works as in 0.28.0

## 0.28.0

- The window "This page is very busy" is gone: scripts always go on. To switch them off for a site, use Start > Scripts on ...
- Pages that change need less work: only the parts that a change touches are laid out again. A step of the pictures on portmaster.games
  took 215 ms on a PC, and now about 65. Small changes that a page keeps making by itself are drawn less often
- Large pages need less memory and open faster: style sheets are no longer kept word by word, and a rule that is there several times counts
  once. The layout of cnn.com took 247 MB and 0.64 s on a PC, and now 121 MB and 0.45 s
- Websites that stayed blank or stopped with script errors work better, such as BBC, IGN, The Verge, archive.org and documentation made with MkDocs:
  computed styles, templates with their content, selectors for states such as `:focus` and `:valid`, `aria` properties, timing marks and more
- Fixed: numbers that a style sheet counts, such as 1.1 and 1.2 in front of headings, were too high when several rules applied. Icons
  that come from a variable (`content: var(--icon)`) are shown

## 0.27.0

- Ports can be installed: a downloaded archive that holds a port is recognised, and after a question put into the `ports` folder with its start
  script and its files where they belong. Before that the browser says what else the port asks for, such as PortMaster or files of the original
  game. "Ports" in Games on this card lists what is installed, and deletes a port together with its folder. A single `.sh` file can go there too
- Files can be sent to websites, such as a screenshot to a forum: press A on the field for it, and choose from the newest pictures next to your
  games, the downloads or any folder. Works in plain forms and in pages with scripts, up to 20 MB at a time. A page only ever gets the
  files that you choose, and the browser's own folder with the logins is not offered

## 0.26.0

- Pages to read without a network: "Keep this page offline" in the menu puts the page on the card, with its style, pictures and fonts, up to
  30 MB each. The start page then has a button for the kept pages, X on one of them deletes it, and when a website cannot be
  reached the kept page is offered. Kept pages run no scripts and fetch nothing
- Links open faster: the browser connects to the website as soon as you rest on a link, before you press A. Nothing is asked for until
  you do. On a PC the first answer of Wikipedia then came after 45 ms instead of 115

## 0.25.0

- Pages that their scripts keep changing react much faster: a small change on a large page took the script's side and the browser's side
  about 65 ms, and now 9 (measured on a PC). Only what changed is written, read and laid in order again; the layout itself takes as long as before
- X opens a menu for the link under the pointer, like the right button of a mouse: its whole address, open it in a new page, bookmark it. For a
  bookmark on the start page also rename, move to the front and remove. Where there is no link, X opens the menu. It was "next link" before
- Fixed: when a script changed the style of an element that already had one of its own, the screen often did not show it

## 0.24.0

- The D-pad reaches the bar at the top: up from the topmost link leads to the address field, left and right to the other buttons, A presses
  them, and down leads back to the page
- Clearer icons in the bar and the menu, from Font Awesome
- More of what new sites are written for. CSS: blend modes, rounding and trigonometry in calc(), hwb() colors, image-set(), clip-path with
  path(), xywh() and rect(), and selectors such as :popover-open, :defined and :dir(). Scripts: popovers, buttons that open dialogs by themselves,
  one open section at a time in <details>, encryption (AES, HMAC, all SHA kinds), listeners that end with a signal, honest answers to
  CSS.supports(), a correct Range and Selection, performance marks, cookieStore, and animations that end where they should
- Scripts find elements by their id about 200 times faster on large pages, and repeated searches about 10 times

## 0.23.0

- Smoother: the bars, and the page behind a dialog, are drawn once and kept, so a picture takes less than half the work while scrolling and a
  quarter in dialogs. New pictures follow the screen's own rhythm, and what comes next in the direction you scroll is painted first
- The right stick starts to scroll softly and rolls to a stop. The page lights up again when a dialog closes
- A calmer look: signs in the menu, switches in the settings that slide over, a softer light on the chosen row, a dark address field on the
  keyboard, a new start page, a soft shadow under the bar, and a scroll bar that steps back when you do not scroll

## 0.22.0

- The mouse pointer changes as on a computer: a hand on links and buttons, a beam where you can type. Links no longer get a box around
  them under the pointer, so a site's own hover effects show better. The directions still have the box, as they have no pointer
- The pointer stays in sight while it rests on a link

## 0.21.0

- When Google turns a search away to check for robots, the browser can use your other search engine from then on without asking:
  choose "Always do that", or Start > Settings > If Google refuses. A note says where the results are from

## 0.20.0

- YouTube: search it, look through channels and playlists, and watch films and live broadcasts full screen, with sound. Links to YouTube on other pages
  and embedded films work too. Its own website is too big for this console, so the browser draws simple pages of its own.
  This needs yt-dlp, a free program that is not part of the browser: it asks before it downloads it (3 MB)
- Signing in, comments, and films that are only for people who signed in do not work

## 0.19.0

- A moving logo while the browser starts. Any button skips it
- Small animations: pages scroll smoothly, dialogs slide in, the light in menus glides, buttons and messages fade.
  They can be turned off: Settings, Animations
- Packed files are unpacked in the background, one at a time, while you go on browsing. The bottom corner shows how far it is, and
  Downloads lists them, where they can be cancelled. Older files with the same name are only replaced if you say so
- B goes back through the pages, then to another open page, then to the start page. Only there it asks whether to close the browser
- A, B, X and Y have their own colors wherever the buttons are named: red, yellow, blue and green
- While a website's scripts are still loading, the reload button stops them
- Fixed: closing the browser could take two presses, with the simple view in between. Versions 0.17.1 and 0.18.0 have this mistake

## 0.18.0

- The bar at the top works with the mouse pointer: back, forward, reload, start page, bookmark, open pages and the menu
- One field for everything, as in other browsers: it shows the address, and a press on it lets you type a search or another address.
  The present address is marked, so typing replaces it
- You can go forward again after going back
- Menus, settings and the on-screen keyboard work with the pointer too. The D-pad does what it did
- To scroll up with the pointer, push it against the very top, over the bar

## 0.17.1

- Fixed: the browser closed by itself on pages that take more than 4 seconds to lay out, such as YouTube, most of all while
  something was downloading. Versions 0.15.0 to 0.17.0 have this mistake
- If something unexpected goes wrong in the browser, it shows the simple view of the page and goes on, and so do the downloads
- When the console tells the browser to end, it does so at once, without asking about downloads. They go on next time
- `log-before.txt` keeps the messages of the run before the last one, in case that one ended badly

## 0.17.0

- The browser opens faster from the second start on: it keeps itself compiled instead of compiling everything every time.
  Measured on a computer, loading its code takes about a third less time
- Pin up to three websites to the start page, where they show large: open one, press Start, **Pin to the start page**
- A new installation starts without bookmarks. Those you have stay

## 0.16.0

- Websites react to the mouse pointer: links and buttons change their looks, and menus that open under the pointer do so.
  If that needs a new layout, it waits until the pointer rests
- The pointer finds what it is on much faster, also while the page scrolls, and what is on the screen is painted first
- Headers that websites fix to the top stay there now, and so do small bars at the bottom and menus beside the text
- The D-pad passes over links that are hidden behind a menu or a popup
- Less memory again, most of all for long texts. Measured on a computer, Wikipedia takes 85 MB instead of 101, and a plain page with 900
  paragraphs 80 instead of 112

## 0.15.0

- The top of a long page shows first, and the rest follows. Measured on a computer, the first look at Wikipedia came after
  0.04 seconds instead of 0.25
- A fifth to a quarter less memory for the same pages, measured on a computer. Pictures are kept no larger than they show, and those far away are let go
- Wide tables, code and rows of pictures scroll sideways: push the right stick to the side, or press left and right on the
  D-pad to go through their links. A thin bar shows where you are
- Small embedded pages show in place, such as sign-up forms, tables and notes, if they work without scripts. Others, and
  those that ask for a password, stay boxes to open
- The mouse pointer chooses what lies on top: a menu over a link, or a button on a card, and no longer what is hidden behind.
  Links that stretch over a whole card work anywhere on it
- Unfinished downloads go on after the browser was closed or the battery ran out, from where they stopped if the website
  allows it. When you close the browser, it asks whether to keep them
- Style rules that depend on the size of a box or on a part of the page (`@container`, `@scope`, `cqw`)

## 0.14.0

- Pages that scripts change follow sooner: only what changed is worked out again. On an R36S, laying out a change
  to a mid-sized page took 0.15 to 0.4 seconds instead of 1.4
- About half the memory after a few pages, measured on a computer
- What pages embed shows as a box, where the page has it: films, forms, comments and other pages. Press it to open it, or to
  play the film if its page names the file. YouTube, Vimeo and maps need a bigger browser, and their boxes say so
- The pages that were open come back after the browser was closed or the battery ran out: select "Continue where you left
  off" on the start page. They are kept with the history, and go with it
- Pages with certain style rules no longer hang, and long text in a field shows from its beginning

## 0.13.0

- A new name: EddieKBrowser. Updates bring it along. The games menu lists it after the next restart of the console, and the
  old entry goes after that. Everything else stays where it was, also this address
- The start page shows small pictures of the pages you visited. They stay on the card, and go with the history
- Start > Send from phone: scan the code, paste an address on the phone, and it opens on the console
- Keyboard: letters with marks (ą, č, é, ü, ...), L2 and R2 move within the text, the .com key goes on to other endings when
  pressed again, and well-known websites are suggested while you type
- Drawings that scripts make on a canvas show, such as charts and codes to scan. No 3D
- Things that keep turning, blinking or bouncing move. Other animations now show how they end, so parts of a page that
  fade in no longer stay invisible
- Gradient letters, blur, shadows and other filters, blurred backgrounds, shapes cut out with clip-path, turned and slanted
  boxes, texts shortened to some lines, progress bars, sliders, and words inside drawings
- Scripts of older pages find forms and their fields by name
- Pages with scripts start a little sooner on the console, also when memory is short
- Pages made with React no longer start over because of an `&` in their text
- Dates, numbers, prices and sorting follow the page's language, in 13 languages, and time zones with their summer time
- For scripts: databases (gone when the page closes), packed streams, rules of style sheets, and many smaller features

## 0.12.0

- Reading view, in the Start menu: just the article, in large letters. B goes back to the full page
- Find on this page, in the Start menu: marks the words, and A and X step through them
- Several open pages: with a link chosen, Start > Open the link in a new page. Start > Open pages lists and closes them
- Stay signed in, if you want: Start > Settings > Website logins keeps logins on the card. It is off at first, because
  anyone with the card could use them
- Scripts that keep the console busy without a break are stopped, and the browser asks whether they may go on
- Pages are laid out faster: a quarter less time on a large page, measured on a computer
- Large pages take up to 40% less memory while scripts change them
- The `speed:` lines in log.txt no longer count the time a website's question was open

## 0.11.0

- .7z, .rar, .tar.gz and .gz files are unpacked too, not just .zip, with a progress bar. If a file is damaged, protected
  with a password or too big for the card, the browser says so, keeps it, and leaves nothing half done
- The browser looks inside discs (.bin, .iso, .cue, .pbp) to tell PlayStation, PSP, Saturn, Sega CD and Dreamcast apart,
  and knows many more kinds of games. BIOS files go to the bios folder
- Games on several discs get a playlist (.m3u), and discs without a .cue get one
- Start > Downloads puts everything that waits there in its folder with one press
- Start > Settings > Downloaded games: games can go to their folder without a question
- Start > Games on this card: look through the game folders, and move, rename, unpack or delete games. Saved games,
  tracks and discs go along
- Google can be chosen under Start > Settings > Search with. Its question about cookies comes only once. If it asks for
  a robot check, the browser offers the same search elsewhere

## 0.10.0

- Dark websites: Start > Settings > Website colors asks sites for their dark colors. Many modern ones have them;
  the others stay as they are. Simple text pages turn dark too
- Pages that keep changing by themselves are drawn again less often while you read, and at once when you press something
- Sites built from web components look right: the styles of a component stay inside it, and components that come
  ready-made in the HTML show. On MDN, links no longer break sentences apart, and search, menus and icons are there

## 0.9.0

- Downloads go on while other pages are open. The corner at the bottom right shows how far they are, and the start page
  names them; Start > Downloads lists them, and stops or continues them. They need the browser to stay open
- Once a zip is here, also one from the background, the browser asks which game folder to unpack it in, and
  deletes the zip afterwards
- Files that a site gives only once, or only after a form, are asked for just once
- Start > Scripts on ... turns the scripts of one website off, and leaves the others alone. The questions that
  a site's scripts ask offer it too
- Scripts can load what a page made itself (blob: and data: addresses)
- Fields that are turned off are not sent with a form, and forms inside a dialog close it
- Pages that scroll inside a box of their own, as many web apps do, show whole, with their background everywhere,
  and their links can be chosen
- Bars that a site keeps at the bottom of the screen come after the page, no longer over the middle of it
- Links in tables with a caption open what was chosen, not one further up or down
- Picture buttons have the size they ask for

## 0.8.0

- Websites show in their own fonts, and icon fonts show icons (WOFF2, WOFF and TrueType, also variable ones).
  Only the files with letters that are on the page are fetched. Start > Settings > Website fonts turns them off
- Headers that a site keeps at the top of the screen stay there, if they are small enough for this one
- Live streams and videos in pieces (HLS, .m3u8) play, in the version that suits the screen
- WebSockets and server events work, for pages that update by themselves

## 0.7.0

- GIF pictures move. They can be stopped under Start > Settings > Moving pictures
- Videos in MP4 and WebM files play full screen, with sound: A pauses, left and right jump, B goes back.
  The first one downloads ffmpeg through the console's own system, if it is not there yet
- More modern sites work: scripts now learn the real size and place of what is on the page, and when you
  scroll. Lists that go on load more as you get there, and links inside a page can scroll to their target
- Sites made with Vite and VitePress, such as vuejs.org, open whole, and those that load their style sheets early show their design
- Long titles no longer run over their neighbours, such as in the game lists of itch.io
- Start page with the real icons of the sites you visited, and the time
- A bar at the top shows that a page is loading
- Less work on heavy pages: their scripts wait until the console has caught up

## 0.6.0

- Settings stay open while you change them: left and right switch a value, and so does A. B closes them
- Websites start at 60% zoom, the browser's own pages at 70% with slightly larger labels
- Smaller mouse pointer
- More modern sites look right, such as those built with Tailwind CSS: new color formats, `@property`,
  nested rules, and more kinds of media queries
- More modern scripts run: streams, SHA-256 checksums, form validation, and many smaller additions
- Faster: style sheets are read once, not each time a page changes, and see-through parts are painted quicker.
  Large sites also need less memory

## 0.5.0

- Faster: large scripts are kept in compiled form, so the next visit to a site starts them sooner
- Faster: finding elements, reading pages and laying them out take about half the processor time
- Faster: a picture that arrives no longer lays the whole page out again if nothing moves
- Websites start at 50% zoom, where most show their full layout. The browser's own pages keep their size.
  A zoom above 100% that you had chosen stays; L2 and R2 change it as before
- More sites run their own layout scripts, such as itch.io
- Fixed: some narrow columns could crash the page renderer, which left the page as simple text

## 0.4.0

- New start page: continue where you left off, recently visited sites, and bookmarks as tiles
- History: pages open again at the place where you stopped reading
- Suggestions above the keyboard, from earlier searches, history and bookmarks
- The search box on the start page also takes addresses
- Choose the search engine: DuckDuckGo, Bing or Brave
- When Google asks for its robot check, the same search can be opened with your search engine

## 0.3.0

- Mouse pointer on the left stick: it slows down over links and scrolls at the edges
- Zoom with L2 and R2, from 60% to 200%
- New look: spinner instead of status texts, round menus and keys, button badges
- The page stays in view while the next one loads
- Settings have their own menu, where the left stick can go back to jumping between links
- Top and end of the page moved from L2 / R2 to a click of the right stick

## 0.2.0

- Faster: connections stay open between requests, instead of a new one for every file
- Faster: style sheets, scripts and pictures are kept on the card for the next visit
- Faster: pictures on the screen load first, the others when you scroll to them
- Clicks reach a page even while it is still downloading things
- Saved website files can be deleted or turned off in the menu
- log.txt says how long each page took

## 0.1.2

- Updates: a clear message when there is no published version, or GitHub is busy
- Updates: no longer depend on file permissions, which some memory cards refuse

## 0.1.1

First release.

- Web pages with their own CSS: flexbox, grid, media queries, gradients, SVG icons
- JavaScript, with same-origin rules and a sandboxed engine
- Downloads that suggest the right games folder, unpack zips and resume
- On-screen keyboard, bookmarks, text size, simple text view
- Online updates from inside the browser, with a way back if a new version does not start
- Installers for Windows, macOS and Linux
