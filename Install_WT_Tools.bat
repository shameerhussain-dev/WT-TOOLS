@echo off
cd /d "%~dp0"
if exist "wt tools\WT_Tools_Setup.exe" (
    start "" "wt tools\WT_Tools_Setup.exe" %*
) else if exist "dist\WT_Tools_Setup.exe" (
    start "" "dist\WT_Tools_Setup.exe" %*
) else if exist "WT_Tools_Setup.exe" (
    start "" "WT_Tools_Setup.exe" %*
) else (
    echo [!] WT_Tools_Setup.exe not found.
    pause
)
