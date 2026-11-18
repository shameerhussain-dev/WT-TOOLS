@echo off
cd /d "%~dp0"
if exist "wt tools\WT_Tools.exe" (
    start "" "wt tools\WT_Tools.exe"
) else (
    echo [!] WT_Tools.exe not found in "wt tools" directory.
    pause
)
