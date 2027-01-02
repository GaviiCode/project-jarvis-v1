@echo off
REM Turns calls from your phone on. "phone_call.bat off" turns them off.
setlocal EnableExtensions DisableDelayedExpansion
title JARVIS PHONE CALLS
if exist "%~dp0.venv\Scripts\python.exe" goto READY
echo Setup has not finished in this folder. Run setup.bat first.
pause
exit /b 1

:READY
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\phone_call.py" %*
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
