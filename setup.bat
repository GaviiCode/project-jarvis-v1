@echo off
title APRIL SETUP
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set "SETUP_EXIT=%ERRORLEVEL%"
echo.
if not "%SETUP_EXIT%"=="0" echo [ERROR] Setup did not finish. Read the message above, then run setup.bat again.
pause
exit /b %SETUP_EXIT%
