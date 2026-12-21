@echo off
setlocal
cd /d "%~dp0"
title IRIS - Local AI Workbench
where py >nul 2>&1
if not errorlevel 1 (
    py -3.12 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        py -3.12 launch.py
        goto end
    )
)
python -c "import sys; assert sys.version_info >= (3,12)" >nul 2>&1
if not errorlevel 1 (
    python launch.py
    goto end
)
echo Install Python 3.12 or newer first: https://www.python.org/downloads/windows/
echo On the installer, select Add Python to PATH. Then reopen this file.
:end
echo.
pause
