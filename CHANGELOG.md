# Changelog

Versions follow [Semantic Versioning](https://semver.org).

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
