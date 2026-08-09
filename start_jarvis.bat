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

REM Give Uvicorn a moment to start
timeout /t 3 /nobreak >nul

echo [OK] Backend startup initiated.
echo.

REM ========================================
REM START JARVIS GUI
REM ========================================

echo Starting JARVIS GUI...
echo.

start "JARVIS GUI" cmd /k "cd /d D:\holo-listener-aid && bun run dev --host 127.0.0.1 --port 8080"

REM Give Bun/Vite time to start
timeout /t 6 /nobreak >nul

echo.
echo ========================================
echo        JARVIS IS STARTING
echo ========================================
echo.
echo Backend:
echo http://127.0.0.1:8000
echo.
echo GUI:
echo http://127.0.0.1:8080
echo.
echo ========================================
echo.

REM ========================================
REM OPEN GUI
REM ========================================

start "" "http://127.0.0.1:8080"

exit