@echo off
rem Starts the TGetter launcher. It checks Python, the packages, the app files and the release
rem signature, offers updates, and starts the app. The first start installs everything first.
setlocal
set "HERE=%~dp0"
if not exist "%HERE%.tools\uv\uv.exe" goto install
if not exist "%HERE%.venv\Scripts\pythonw.exe" goto install
goto start

:install
echo First start: installing uv, Python and the packages into this folder...
powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%install.ps1"
if errorlevel 1 (
    pause
    exit /b 1
)

:start
set "UV_PYTHON_INSTALL_DIR=%HERE%.tools\python"
set "UV_CACHE_DIR=%HERE%.tools\cache"
set "UV_PYTHON_PREFERENCE=only-managed"
set "TGC_UV=%HERE%.tools\uv\uv.exe"
rem uvw runs the launcher without a console window.
start "" "%HERE%.tools\uv\uvw.exe" run --no-project --python 3.13 "%HERE%tg_launcher.py"
