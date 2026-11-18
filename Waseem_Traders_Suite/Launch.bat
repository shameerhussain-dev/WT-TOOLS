@echo off
setlocal EnableDelayedExpansion
title Waseem Traders - Business Suite (Testing Console)
cd /d "%~dp0"

set "PY_EXE="
where py >nul 2>&1
if %ERRORLEVEL% equ 0 (
    for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do (
        if exist "%%I" set "PY_EXE=%%I"
    )
)

if not defined PY_EXE (
    if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    ) else if exist "%ProgramFiles%\Python311\python.exe" (
        set "PY_EXE=%ProgramFiles%\Python311\python.exe"
    )
)

if not defined PY_EXE (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        echo %%I | findstr /i "WindowsApps" >nul
        if errorlevel 1 (
            if not defined PY_EXE set "PY_EXE=%%I"
        )
    )
)

if not defined PY_EXE (
    echo.
    echo ========================================================
    echo  ERROR: Python 3 was not detected on this system.
    echo  Please install Python 3.10 or higher.
    echo ========================================================
    echo.
    pause
    exit /b 1
)

echo ========================================================
echo  WASEEM TRADERS TANDA - BUSINESS SUITE
echo ========================================================
echo [*] Python: "!PY_EXE!"

"!PY_EXE!" -c "import fastapi, webview, openpyxl, reportlab" >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [*] Installing required packages...
    "!PY_EXE!" -m pip install -r requirements.txt
    if %ERRORLEVEL% neq 0 (
        echo [!] Dependency installation failed.
        pause
        exit /b 1
    )
)

echo [*] Launching Desktop Application Window...
"!PY_EXE!" app.py %*

if %ERRORLEVEL% neq 0 (
    echo.
    echo ========================================================
    echo  Application stopped with exit code %ERRORLEVEL%
    echo ========================================================
    pause
)
