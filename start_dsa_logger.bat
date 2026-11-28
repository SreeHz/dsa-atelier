@echo off
setlocal enabledelayedexpansion

set "BASE_DIR=%~dp0"
if "%BASE_DIR:~-1%"=="\" set "BASE_DIR=%BASE_DIR:~0,-1%"

if "%DSA_LOGGER_PORT%"=="" set "DSA_LOGGER_PORT=8765"
set "URL=http://127.0.0.1:%DSA_LOGGER_PORT%"
set "HEALTH_URL=%URL%/api/state"

if exist "%BASE_DIR%\.venv\Scripts\python.exe" (
    set "PYTHON_BIN=%BASE_DIR%\.venv\Scripts\python.exe"
) else (
    set "PYTHON_BIN=python"
)

if not exist "%BASE_DIR%\data" mkdir "%BASE_DIR%\data"

"%PYTHON_BIN%" -c "import sys, urllib.request; r = urllib.request.urlopen('%HEALTH_URL%', timeout=1); sys.exit(0 if r.status == 200 else 1)" >nul 2>&1
if errorlevel 1 (
    echo Starting DSA Atelier server on %URL%...
    start "" /B "%PYTHON_BIN%" "%BASE_DIR%\app\server.py" --port %DSA_LOGGER_PORT% > "%BASE_DIR%\data\server.log" 2>&1

    set "READY=0"
    for /L %%i in (1,1,40) do (
        "%PYTHON_BIN%" -c "import sys, urllib.request; r = urllib.request.urlopen('%HEALTH_URL%', timeout=1); sys.exit(0 if r.status == 200 else 1)" >nul 2>&1
        if not errorlevel 1 (
            set "READY=1"
            goto :open_browser
        )
        timeout /t 1 /nobreak >nul
    )
    if "!READY!"=="0" (
        echo Failed to start DSA Atelier server. Check "%BASE_DIR%\data\server.log".
        exit /b 1
    )
)

:open_browser
start "" "%URL%"
endlocal
