@echo off
REM Start Punarnava (native Windows). Add --browser to open it in your browser instead.
cd /d "%~dp0.."
set PYTHONUTF8=1
".venv\Scripts\python.exe" -m punarnava.app %*
if errorlevel 1 pause
