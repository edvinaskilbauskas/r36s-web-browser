<#
.SYNOPSIS
  Puts EddieKBrowser, the web browser for the R36S, onto the console's memory card.
.DESCRIPTION
  Finds the games partition (EASYROMS), downloads the latest release, checks it
  and copies it. Only ports\webbrowser, and EddieKBrowser.sh in ports and tools
  (Web Browser.sh before version 0.13.0), are touched. Games, saves and bookmarks
  stay as they are.
.EXAMPLE
  .\install.ps1
.EXAMPLE
  .\install.ps1 -Card E:\
.EXAMPLE
  .\install.ps1 -Uninstall
#>
param(
    [string]$Card,          # games partition, for example E:\
    [string]$Zip,           # a release zip you already have
    [switch]$Uninstall,
    [switch]$Yes            # do not ask
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'      # the progress bar makes downloads crawl
$Repo = 'edvinaskilbauskas/r36s-web-browser'
$Url = "https://github.com/$Repo/releases/latest/download/r36s-web-browser.zip"

function Test-Games([string]$Path) {
    if (-not (Test-Path -LiteralPath (Join-Path $Path 'ports') -PathType Container)) { return $false }
    $known = 'gb', 'gba', 'gbc', 'nes', 'snes', 'psx', 'bios', 'megadrive', 'n64', 'tools' |
        Where-Object { Test-Path -LiteralPath (Join-Path $Path $_) -PathType Container }
    return @($known).Count -ge 3
}

function Find-Card {
    $found = @([IO.DriveInfo]::GetDrives() |
        Where-Object { $_.IsReady -and (Test-Games $_.RootDirectory.FullName) } |
        ForEach-Object { $_.RootDirectory.FullName })
    if ($found.Count -eq 0) {
        throw @'
No games partition found.
  1. Start the console once with this card: the first start creates the partition.
  2. Put the card in this computer. A drive called EASYROMS should appear.
     If Windows offers to format another drive, choose Cancel: that is the console's system.
  3. Run this again, or name the drive yourself:  .\install.ps1 -Card E:\
'@
    }
    if ($found.Count -gt 1) { throw "More than one games partition found: $($found -join ', ').  Pick one with -Card." }
    return $found[0]
}

function Confirm-Step([string]$Question) {
    if ($Yes) { return $true }
    return (Read-Host "$Question [y/N]") -match '^(y|yes)$'
}

function Get-Version([string]$Root) {
    $app = Join-Path (Join-Path $Root 'ports') 'webbrowser'
    $file = Join-Path $app 'VERSION'
    if (Test-Path -LiteralPath $file) { return (Get-Content -LiteralPath $file -Raw).Trim() }
    if (Test-Path -LiteralPath $app) { return 'an earlier one' }
    return 'none'
}

function Install-Browser([string]$Root) {
    $work = Join-Path ([IO.Path]::GetTempPath()) ('r36s-web-browser-' + [Guid]::NewGuid())
    New-Item -ItemType Directory -Path $work | Out-Null
    try {
        if ($Zip) { $source = (Resolve-Path -LiteralPath $Zip).ProviderPath }
        else {
            Write-Host 'Downloading the latest release...'
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            $source = Join-Path $work 'r36s-web-browser.zip'
            Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $source
            Invoke-WebRequest -UseBasicParsing -Uri "$Url.sha256" -OutFile "$source.sha256"
            $want = ((Get-Content -LiteralPath "$source.sha256" -Raw) -split '\s+')[0]
            $got = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
            if ($want -ne $got) { throw 'The download is damaged (checksum differs). Try again.' }
        }
        $files = Join-Path $work 'files'
        try { Expand-Archive -LiteralPath $source -DestinationPath $files | Out-Null }
        catch { throw "$source is not a working zip file." }
        if ((Get-Version $files) -eq 'none') { throw "$source is not a release of this browser." }

        # Releases carry the launcher under its old name, which older versions need to update.
        foreach ($folder in 'ports', 'tools') {
            $old = Join-Path (Join-Path $files $folder) 'Web Browser.sh'
            if (Test-Path -LiteralPath $old) { Rename-Item -LiteralPath $old -NewName 'EddieKBrowser.sh' }
        }

        Write-Host ''
        Write-Host "  Card:       $Root"
        Write-Host "  Installed:  $(Get-Version $Root)"
        Write-Host "  New:        $(Get-Version $files)"
        Write-Host ''
        if (-not (Confirm-Step 'Install?')) { Write-Host 'Nothing changed.'; return }

        $base = (Get-Item -LiteralPath $files).FullName
        foreach ($file in Get-ChildItem -LiteralPath $files -Recurse -File) {
            $target = Join-Path $Root $file.FullName.Substring($base.Length + 1)
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $target -Force
            if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
                throw "The card did not store $target correctly. It may be failing: back up your saves."
            }
        }
        Remove-Launchers $Root @('Web Browser.sh')
        Write-Host "Done. $(Get-Version $Root) is on the card, and every file was checked."
        Write-Host ''
        Write-Host '  1. Right-click the drive, choose Eject, then put the card back in the console.'
        Write-Host '  2. Connect: Options > Wifi'
        Write-Host '  3. Open:    Ports > EddieKBrowser'
    }
    finally { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}

function Remove-Launchers([string]$Root, [string[]]$Names) {
    foreach ($folder in 'ports', 'tools') {
        foreach ($name in $Names) {
            $path = Join-Path (Join-Path $Root $folder) $name
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
    }
}

function Uninstall-Browser([string]$Root) {
    if ((Get-Version $Root) -eq 'none') { throw "The browser is not installed on $Root" }
    if (-not (Confirm-Step "Remove the browser, with its bookmarks and settings, from ${Root}?")) { Write-Host 'Nothing changed.'; return }
    $ports = Join-Path $Root 'ports'
    $app = Join-Path $ports 'webbrowser'
    if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force }
    Remove-Launchers $Root @('EddieKBrowser.sh', 'Web Browser.sh')
    Write-Host 'Removed. Games you downloaded are still there.'
}

if (-not $Card) { $Card = Find-Card }
elseif (-not (Test-Games $Card)) { throw "$Card does not look like the console's games partition (it should have 'ports', 'gb', 'nes'... in it)" }
$Card = (Get-Item -LiteralPath $Card).FullName
if ($Uninstall) { Uninstall-Browser $Card } else { Install-Browser $Card }
