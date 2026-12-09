@echo off
rem TGetter installer: gets uv, then Python and the locked packages (see install.ps1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 (
    pause
    exit /b 1
)
pause
