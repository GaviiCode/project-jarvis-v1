@echo off
setlocal

REM ============================================================
REM PORTABLE JARVIS WAKE LISTENER LAUNCHER
REM ============================================================

REM %~dp0 = folder containing this BAT file
set "JARVIS_ROOT=%~dp0"

REM Remove trailing backslash
if "%JARVIS_ROOT:~-1%"=="" set "JARVIS_ROOT=%JARVIS_ROOT:~0,-1%"

echo.
echo ============================================================
echo              JARVIS WAKE LISTENER
echo ============================================================
echo.
echo [JARVIS] Project root:
echo %JARVIS_ROOT%
echo.

cd /d "%JARVIS_ROOT%"

if errorlevel 1 (
echo [ERROR] Could not access JARVIS project directory.
echo.
pause
exit /b 1
)

echo [JARVIS] Starting wake listener...
echo.

python wake_launcher.py

echo.
echo [JARVIS] Wake listener stopped.
echo.

pause
endlocal
