@echo off
rem Double-click this file to install EddieKBrowser, the web browser for the R36S, onto the memory card.
rem It runs install.ps1 from the same folder, or from GitHub if that is not there.
setlocal
if exist "%~dp0install.ps1" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/edvinaskilbauskas/r36s-web-browser/main/install.ps1 | iex"
)
set RESULT=%ERRORLEVEL%
echo.
if not defined CI pause
exit /b %RESULT%
