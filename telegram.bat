@echo off
REM Turns Telegram on. "telegram.bat off" turns it off.
setlocal EnableExtensions DisableDelayedExpansion
title JARVIS TELEGRAM
if exist "%~dp0.venv\Scripts\python.exe" goto READY
echo Setup has not finished in this folder. Run setup.bat first.
pause
exit /b 1

:READY
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\telegram_setup.py" %*
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
