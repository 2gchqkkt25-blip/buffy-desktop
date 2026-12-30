@echo off
REM Buffy Desktop 2.0.2 - one-click local setup
REM Requires Python 3.13 for Windows (https://www.python.org/downloads/windows/)
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel% neq 0 (
    echo Python launcher ^(py^) not found. Install Python 3.13 for Windows first:
    echo https://www.python.org/downloads/windows/
    pause
    exit /b 1
)

py -3.13 --version >nul 2>nul
if %errorlevel% neq 0 (
    echo Python 3.13 was not found. Install it from https://www.python.org/downloads/windows/
    pause
    exit /b 1
)

echo Installing Buffy Desktop 2.0.2 ...
py -3.13 setup_local.py
if %errorlevel% neq 0 (
    echo.
    echo Setup failed. See the output above.
    pause
    exit /b 1
)

echo.
echo Done. Copy the Command line printed above into Freebuff Desktop:
echo Integrations -^> Custom MCP -^> This computer, Name: buffy-desktop
pause
endlocal
