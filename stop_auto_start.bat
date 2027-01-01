@echo off
setlocal
title STOP JARVIS AUTO-START

REM Stops JARVIS from starting by itself on this PC.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\remove_auto_start.ps1" -StopListener
if errorlevel 1 (
    echo.
    echo Something could not be removed. Right-click this file, choose
    echo "Run as administrator", and try again.
) else (
    echo.
    echo Done. JARVIS now starts only when you open it.
)
echo.
pause
