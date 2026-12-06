@echo off
REM Windows shortcut: starts Punarnava inside WSL (Ubuntu). The window opens via WSLg.
REM Put a shortcut to this file on your desktop / Start menu.
wsl.exe -d Ubuntu -- bash -lc "cd ~/punarnava && .venv/bin/python -m punarnava.app"
