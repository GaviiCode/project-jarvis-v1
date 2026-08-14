@echo off
setlocal EnableExtensions EnableDelayedExpansion

title PROJECT JARVIS LAUNCHER

echo.
echo ============================================================
echo                    PROJECT JARVIS
echo ============================================================
echo.


REM ============================================================
REM CONFIGURATION
REM ============================================================

set "BACKEND_DIR=D:\Freaky Downloads\project-jarvis-main"
set "GUI_DIR=D:\Freaky Downloads\holo-listener-aid"

set "BACKEND_HOST=127.0.0.1"
set "BACKEND_PORT=8000"

set "GUI_HOST=127.0.0.1"
set "GUI_PORT=8080"


REM ============================================================
REM CHECK DIRECTORIES
REM ============================================================

echo [JARVIS] Checking directories...
echo.

if not exist "%BACKEND_DIR%" (
    echo [ERROR] Backend directory does not exist:
    echo %BACKEND_DIR%
    echo.
    pause
    exit /b 1
)

if not exist "%GUI_DIR%" (
    echo [ERROR] GUI directory does not exist:
    echo %GUI_DIR%
    echo.
    pause
    exit /b 1
)

echo [JARVIS] Backend directory OK.
echo [JARVIS] GUI directory OK.
echo.


REM ============================================================
REM CHECK BACKEND
REM ============================================================

echo ============================================================
echo                    CHECKING BACKEND
echo ============================================================
echo.

curl.exe -s --max-time 2 ^
    http://%BACKEND_HOST%:%BACKEND_PORT%/health ^
    >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [BACKEND] Already running.
    goto BACKEND_READY
)

echo [BACKEND] Not running.
echo.


REM ============================================================
REM START BACKEND
REM ============================================================

echo ============================================================
echo                    STARTING BACKEND
echo ============================================================
echo.

echo [BACKEND] Directory:
echo %BACKEND_DIR%
echo.

echo [BACKEND] Starting FastAPI / Uvicorn...
echo.

start "JARVIS BACKEND" /D "%BACKEND_DIR%" cmd /k ^
"python -m uvicorn api.server:app --host %BACKEND_HOST% --port %BACKEND_PORT%"

echo [BACKEND] Process launched.
echo.


REM ============================================================
REM WAIT FOR BACKEND
REM ============================================================

echo ============================================================
echo                    WAITING FOR BACKEND
echo ============================================================
echo.

set /a BACKEND_ATTEMPTS=0

:WAIT_BACKEND

set /a BACKEND_ATTEMPTS+=1

curl.exe -s --max-time 2 ^
    http://%BACKEND_HOST%:%BACKEND_PORT%/health ^
    >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [BACKEND] BACKEND IS READY.
    goto BACKEND_READY
)

echo [BACKEND] Waiting... !BACKEND_ATTEMPTS!/60

if !BACKEND_ATTEMPTS! GEQ 60 (
    echo.
    echo ============================================================
    echo              BACKEND FAILED TO START
    echo ============================================================
    echo.
    echo Check the JARVIS BACKEND terminal for the error.
    echo.
    pause
    exit /b 1
)

timeout /t 1 /nobreak >nul

goto WAIT_BACKEND


REM ============================================================
REM BACKEND READY
REM ============================================================

:BACKEND_READY

echo.
echo ============================================================
echo                    BACKEND READY
echo ============================================================
echo.

echo [BACKEND] http://%BACKEND_HOST%:%BACKEND_PORT%
echo.
echo [BACKEND] Health check successful.
echo.


REM ============================================================
REM CHECK GUI
REM ============================================================

echo ============================================================
echo                     CHECKING GUI
echo ============================================================
echo.

curl.exe -s --max-time 2 ^
    http://%GUI_HOST%:%GUI_PORT% ^
    >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [GUI] Already running.
    goto GUI_READY
)

echo [GUI] Not running.
echo.


REM ============================================================
REM START GUI
REM ============================================================

echo ============================================================
echo                     STARTING GUI
echo ============================================================
echo.

echo [GUI] Directory:
echo %GUI_DIR%
echo.

echo [GUI] Starting Vite...
echo.

start "JARVIS GUI" /D "%GUI_DIR%" cmd /k ^
"npm.cmd run dev -- --host %GUI_HOST%"

echo [GUI] Process launched.
echo.


REM ============================================================
REM WAIT FOR GUI
REM ============================================================

echo ============================================================
echo                     WAITING FOR GUI
echo ============================================================
echo.

set /a GUI_ATTEMPTS=0

:WAIT_GUI

set /a GUI_ATTEMPTS+=1

curl.exe -s --max-time 2 ^
    http://%GUI_HOST%:%GUI_PORT% ^
    >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [GUI] GUI IS READY.
    goto GUI_READY
)

echo [GUI] Waiting... !GUI_ATTEMPTS!/60

if !GUI_ATTEMPTS! GEQ 60 (
    echo.
    echo ============================================================
    echo                GUI FAILED TO START
    echo ============================================================
    echo.
    echo Check the JARVIS GUI terminal for the error.
    echo.
    pause
    exit /b 1
)

timeout /t 1 /nobreak >nul

goto WAIT_GUI


REM ============================================================
REM GUI READY
REM ============================================================

:GUI_READY

echo.
echo ============================================================
echo                    JARVIS IS READY
echo ============================================================
echo.

echo [BACKEND]
echo http://%BACKEND_HOST%:%BACKEND_PORT%
echo.

echo [GUI]
echo http://%GUI_HOST%:%GUI_PORT%
echo.

echo [VOICE]
echo Voice system is initialized by the backend.
echo.

echo ============================================================
echo                 PROJECT JARVIS ONLINE
echo ============================================================
echo.

echo [JARVIS] Opening GUI...
echo.

start "" "http://%GUI_HOST%:%GUI_PORT%"

echo.
echo [JARVIS] Launcher finished.
echo [JARVIS] Backend and GUI are running in their own windows.
echo.

endlocal
exit /b 0