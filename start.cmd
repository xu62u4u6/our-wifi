@echo off
REM Launch the tray app without a console.
start "" "%~dp0.venv\Scripts\pythonw.exe" -m our_wifi
