@echo off
REM Opens the JARVIS Setup window. "setup.bat --text" uses this console instead.
setlocal EnableExtensions DisableDelayedExpansion
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if /i "%~1"=="--text" goto TEXT
if not exist "%~dp0installer\JarvisSetup.ps1" goto TEXT
start "" /D "%~dp0." "%PS%" -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "%~dp0installer\JarvisSetup.ps1" %1
exit /b 0

:TEXT
title APRIL SETUP
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set "SETUP_EXIT=%ERRORLEVEL%"
echo.
if not "%SETUP_EXIT%"=="0" echo [ERROR] Setup did not finish. Read the message above, then run setup.bat again.
pause
exit /b %SETUP_EXIT%
