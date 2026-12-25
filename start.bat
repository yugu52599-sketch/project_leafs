@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\start.ps1"
if errorlevel 1 (
  echo.
  echo Startup failed. Press any key to close.
  pause >nul
)
endlocal
