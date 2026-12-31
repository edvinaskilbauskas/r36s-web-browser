# Installing, step by step

You need the console's memory card and a computer with a card reader. Nothing in
the console's system is changed; the browser is a folder on the games partition.

## Before you start

1. **New card?** Start the console with it once and wait for the game menu. The first
   start creates the games partition; anything copied before is lost.
2. Shut the console down (**Start > Quit > Shutdown**) and take the card out. If your
   console has two slots and your games are on the second card, use that one.
3. Put it in your computer. A drive called **EASYROMS** appears, with folders like `gb`,
   `nes` and `ports`.

> [!WARNING]
> Windows may offer to **format** another drive on the same card. Choose **Cancel**:
> that is the console's system, which Windows cannot read.

## Windows

Open **PowerShell** (Start menu, type `powershell`) and paste:

```powershell
irm https://raw.githubusercontent.com/edvinaskilbauskas/r36s-web-browser/main/install.ps1 | iex
```

Or without typing: download
[`install.bat`](https://github.com/edvinaskilbauskas/r36s-web-browser/releases/latest/download/install.bat)
and double-click it. Windows may warn about an unknown file; choose **More info > Run anyway**.

## macOS and Linux

Open a terminal and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/edvinaskilbauskas/r36s-web-browser/main/install.sh | bash
```

The script is tested on Linux. It is written for macOS too, but has not been tried on a Mac yet:
please [report](https://github.com/edvinaskilbauskas/r36s-web-browser/issues) how it goes.

macOS may ask whether Terminal can use files on a removable volume. Allow it.

## What the installer does

It looks for the games partition, downloads the latest release, checks it against its
checksum, shows what it found and asks before writing. Then it compares every file on
the card with the original. It writes only these:

```
ports/EddieKBrowser.sh
ports/webbrowser/
tools/EddieKBrowser.sh
```

### Options

Download the script first to use these.

| | macOS, Linux | Windows |
| --- | --- | --- |
| Name the card yourself | `./install.sh /path/to/EASYROMS` | `.\install.ps1 -Card E:\` |
| Install a zip you already have | `./install.sh --zip FILE` | `.\install.ps1 -Zip FILE` |
| Do not ask | `./install.sh --yes` | `.\install.ps1 -Yes` |
| Remove the browser | `./install.sh --uninstall` | `.\install.ps1 -Uninstall` |

If Windows refuses to run the script: `powershell -ExecutionPolicy Bypass -File install.ps1`.

## By hand

1. Download [`r36s-web-browser.zip`](https://github.com/edvinaskilbauskas/r36s-web-browser/releases/latest/download/r36s-web-browser.zip).
2. Unpack it **onto the EASYROMS drive itself**, not into a new folder. Let it merge
   with the `ports` and `tools` folders that are already there.
3. Check that `ports/Web Browser.sh` and `ports/webbrowser/browser.py` exist. The first one is still named as it was
   before version 0.13.0. The browser renames it to `EddieKBrowser.sh` itself, see below.

## First start

1. **Eject** the card on the computer (right-click, Eject) before you pull it out.
   Skipping this is the most common way these cards get damaged.
2. Start the console and connect under **Options > Wifi**. Many R36S models have no
   built-in Wi-Fi and need a USB adapter in the OTG port.
3. Open **Ports > EddieKBrowser** (**Web Browser** if you unpacked the zip by hand). It is also under **Options > Tools**.

## Updating and removing

Update on the console: **Start > Updates > Look for a new version**. Or run the installer
again on your computer. Either way, bookmarks and settings are kept.

Up to version 0.12.0 it was called Web Browser. After the update, the games menu lists both names once the console was
restarted. Open **EddieKBrowser**, and the old entry is gone after the next restart.

To remove the browser, use the uninstall option above, or delete the two
`EddieKBrowser.sh` files (or `Web Browser.sh`) and the folder `ports/webbrowser`. Games you downloaded stay.

Something not working? See [troubleshooting](TROUBLESHOOTING.md).
