@echo off
REM Double-click to install (or update) Punarnava natively on Windows. Safe to rerun.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
pause
