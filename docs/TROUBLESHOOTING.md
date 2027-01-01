# Troubleshooting

**Something went wrong?** Choose **Start > Report a problem** in the browser, best right after it happened. It writes a text file with what is needed
to find the mistake, without addresses or names, and shows it to you. Nothing is sent. To pass it on, press **Copy to the phone** there, scan the code,
and attach the file to a [new issue](https://github.com/edvinaskilbauskas/r36s-web-browser/issues/new?template=bug.yml). The file is also on the card,
in `ports/webbrowser/reports`.

If the browser does not start at all: `ports/webbrowser/log.txt` on the card has the details of the last run, and `log-before.txt` those of the one before.

| Problem | What to do |
| --- | --- |
| **The installer finds no card** | Open the EASYROMS drive in your file manager first. If it still fails, [name the drive yourself](INSTALL.md#options). |
| **The card cannot be written to** | Check the lock switch on the adapter. Otherwise the file system is probably damaged: copy your saves to the computer first, then repair it (Windows: drive Properties > Tools > Check; macOS: Disk Utility > First Aid; Linux: `fsck.exfat` on the unmounted partition). |
| **Not in the Ports menu** | Check that `ports/EddieKBrowser.sh` (or `ports/Web Browser.sh`, its old name) is directly in `ports`, on the card your games are on. Then restart the console. It is not listed inside PortMaster, which is a separate shop. |
| **It starts and closes again** | Look at `log.txt`, and open an issue with it. |
| **It closes by itself** | It says so at the next start. Then choose **Start > Report a problem**: the report has the log of the run before. |
| **"Too little memory"** | The page needs more than the console has. Reload it, close other pages under **Start > Open pages**, or turn its scripts off. |
| **A picture is missing** | Pictures of more than about 30 megapixels are left out, as they would use up the memory. |
| **Every secure site fails** | The console has no clock battery, so the date may be wrong right after a start. Wait a minute with Wi-Fi connected, or set the time in Options. |
| **An update fails** | Check Wi-Fi and try again; nothing changes until a download is complete and checked. Running the [installer](INSTALL.md) again always works too. |
| **YouTube "needs a newer system"** | The helper for YouTube, yt-dlp, needs Python 3.11 or newer, which comes with the console's system. A newer system image may have it; everything else in the browser works without. |
| **"Update undone"** | The new version did not start, so the previous one was put back. Please open an issue with `log.txt`. |
| **A site is slow or looks broken** | Its line starting with `speed:` in `log.txt` shows where the time went. Under **Start > Settings**, set **Page style** to simple text, or turn **JavaScript** off. |
| **A page makes everything slow** | Its scripts never pause. **Start > Scripts on ...** switches them off for that site; it can still be read, and links work. |
| **"Please allow ads" or "failed to load"** | This browser cannot show ads, even with **Ads and trackers** set to allowed, and some sites notice. If the message has a Cancel button, press it. Otherwise turn **JavaScript** off under **Start > Settings**; many sites work without it. |
| **"Are you human" check** | Press it and follow what it says; pictures to choose may be further down the page. It needs **JavaScript** and **Page style** on. Some sites still do not accept this browser: open those on a phone or computer. |
| **"Google asks for a check"** | Google asks for a robot check after many searches in a short time. Complete the check, or search with another engine for now. |
| **"The file was kept"** | It could not be unpacked, and the message says why. Files with a password, or in several parts (`.part1.rar`, `.7z.001`), have to be unpacked on a computer. |
| **The phone cannot open the code's page** | Phone and console have to be in the same Wi-Fi, not a guest network, and **Phone: files and saves** has to stay open on the console. Mobile data on the phone can get in the way: turn it off for a moment. |
| **Sending from the phone stops** | Phones stop pages when their screen goes off. Keep the page open and the phone awake; it goes on by itself where it was. |
| **A save from the phone finds no game** | It has to be called like the game: `Tetris.sav` for `Tetris.gb`. Rename the one or the other (**Start > Games on this card**) and send it again. |
| **I replaced the wrong save** | The older one is in a zip in `backup/saves` on the card, and on the phone's page under **Saves that were replaced**. Copy it to the phone and send it back. |
| **The games menu lists the browser twice** | It has a new name since version 0.13.0. Open **EddieKBrowser**, and the old entry is gone after the next restart of the console. |
| **A download in the background does not move on** | It needs Wi-Fi, and pauses while the console sleeps. Open the browser to see it under **Start > Downloads**. `log-downloads.txt`, next to `log.txt`, has the details. Websites that cannot send the rest of a file start it over when the browser closes or opens. |
| **A downloaded game is not listed** | Let the browser restart the game list when you leave, or restart the console. |
