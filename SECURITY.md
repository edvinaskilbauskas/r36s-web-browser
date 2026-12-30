# Security

Please report security problems privately, with **Report a vulnerability** under this
repository's **Security** tab, and not in a public issue. Only the latest release gets fixes.

## How the browser protects the console

- TLS certificates are always checked. There is no way to click past an error.
- Page scripts run in their own process (`jshost`), and layout and painting in another
  (`pagehost`). Both drop their rights at start: a seccomp filter leaves them no way
  to open files, start programs or use the network, and their memory is limited.
- The app makes requests on behalf of scripts. It applies the same-origin policy and
  refuses access from websites to devices in your home network.
- Updates come only from this repository's releases, over a checked connection, and have to
  match the release's checksum. They can write only the browser's own files. They are not
  signed separately, so they are as safe as this GitHub account.
- Cookies and site storage stay in memory and are gone on exit.
- Style sheets, scripts and pictures are kept on the card (`ports/webbrowser/cache`), where
  servers allow it, and separately for each site. Pages themselves are not. Large scripts are
  also kept compiled: only for the site that used them, and run only in the same sandbox. These files show
  which sites were visited; **Start > Settings > Saved website files** deletes them or turns this off.
- The history (`ports/webbrowser/history.json`) holds visited addresses, how far they were read, and
  searches. It stays on the card, unencrypted. Suggestions while typing come only from it and your
  bookmarks; nothing is sent while you type. **Start > Settings > History** deletes it or turns it off.

This is a hobby project that has not been audited. Do not use it for banking or for
accounts that matter to you.
