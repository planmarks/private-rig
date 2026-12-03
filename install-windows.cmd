@echo off
rem Double-click to install or update Local AI on Windows.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\install.ps1" %*
pause
