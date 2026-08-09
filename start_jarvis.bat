@echo off
title PROJECT JARVIS
color 0A

echo ========================================
echo           PROJECT JARVIS
echo ========================================
echo.
echo Starting JARVIS backend...
echo.

REM ========================================
REM START PYTHON BACKEND
REM ========================================

start "JARVIS Backend" cmd /k "cd /d D:\Freaky Downloads\project-jarvis-main && python -m uvicorn api.server:app --host 127.0.0.1 --port 8000"

timeout /t 3 /nobreak >nul

REM ========================================
REM START JARVIS GUI
REM ========================================

echo Starting JARVIS GUI...
echo.

start "JARVIS GUI" cmd /k "cd /d D:\holo-listener-aid && bun run dev --host 127.0.0.1 --port 8080"

timeout /t 6 /nobreak >nul

REM ========================================
REM OPEN GUI
REM ========================================

echo.
echo ========================================
echo        JARVIS IS STARTING
echo ========================================
echo.
echo Backend:
echo http://127.0.0.1:8000
echo.
echo GUI:
echo http://localhost:8080
echo.
echo ========================================
echo.

start "" "http://localhost:8080"

exit