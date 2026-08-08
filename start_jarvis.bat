@echo off
title PROJECT JARVIS

echo ========================================
echo           PROJECT JARVIS
echo ========================================
echo.
echo Starting JARVIS backend...
echo.

start "JARVIS Backend" cmd /k "cd /d D:\Freaky Downloads\project-jarvis-main && python -m uvicorn api.server:app --host 127.0.0.1 --port 8000"

timeout /t 3 /nobreak >nul

echo Starting JARVIS GUI...
echo.

start "JARVIS GUI" cmd /k "cd /d D:\Freaky Downloads\holo-listener-aid && bun run dev"

timeout /t 5 /nobreak >nul

echo.
echo ========================================
echo       JARVIS IS STARTING
echo ========================================
echo.
echo Backend: http://127.0.0.1:8000
echo GUI:     http://localhost:8080
echo.

start "" "http://localhost:8080"

exit
