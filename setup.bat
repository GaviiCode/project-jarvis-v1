@echo off
REM Opens the JARVIS Setup window. "setup.bat --text" uses this console instead.
setlocal EnableExtensions DisableDelayedExpansion
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if /i "%~1"=="--text" goto TEXT
if not exist "%~dp0installer\JarvisSetup.ps1" goto TEXT
set "JARVIS_SETUP_ROOT=%~dp0"
set "JARVIS_SETUP_OPTION=%~1"
REM Start the window without a console. Windows Terminal ignores requests to hide one later.
"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; $quote = [char]34; $start = New-Object Diagnostics.ProcessStartInfo $env:PS; $start.Arguments = '-NoProfile -ExecutionPolicy Bypass -STA -File ' + $quote + $env:JARVIS_SETUP_ROOT + 'installer\JarvisSetup.ps1' + $quote + ' ' + $env:JARVIS_SETUP_OPTION; $start.WorkingDirectory = $env:JARVIS_SETUP_ROOT; $start.UseShellExecute = $false; $start.CreateNoWindow = $true; [void][Diagnostics.Process]::Start($start)"
if errorlevel 1 goto TEXT
exit /b 0

:TEXT
title APRIL SETUP
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set "SETUP_EXIT=%ERRORLEVEL%"
echo.
if not "%SETUP_EXIT%"=="0" echo [ERROR] Setup did not finish. Read the message above, then run setup.bat again.
pause
exit /b %SETUP_EXIT%
