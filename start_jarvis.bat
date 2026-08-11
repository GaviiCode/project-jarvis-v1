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

if not exist "%BACKEND_DIR%" (
    echo.
    echo [ERROR] Backend directory does not exist:
    echo %BACKEND_DIR%
    pause
    exit /b 1
)

if not exist "%GUI_DIR%" (
    echo.
    echo [ERROR] GUI directory does not exist:
    echo %GUI_DIR%
    pause
    exit /b 1
)

echo [JARVIS] Directories OK.
echo.

REM ============================================================
REM CHECK IF BACKEND IS ALREADY RUNNING
REM ============================================================

echo ============================================================
echo                 CHECKING BACKEND
echo ============================================================
echo.

curl.exe -s --max-time 2 http://%BACKEND_HOST%:%BACKEND_PORT%/health >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [JARVIS] Backend is already running.
    goto BACKEND_READY
)

echo [JARVIS] Backend is not running.
echo.

REM ============================================================
REM START BACKEND
REM ============================================================

echo ============================================================
echo                 STARTING BACKEND
echo ============================================================
echo.

echo [JARVIS] Backend:
echo %BACKEND_DIR%
echo.

echo [JARVIS] Starting Uvicorn...

start "JARVIS BACKEND" /D "%BACKEND_DIR%" cmd /c ^
"python -m uvicorn api.server:app --host %BACKEND_HOST% --port %BACKEND_PORT% > backend_startup.log 2>&1"

echo [JARVIS] Backend process launched.
echo.

REM ============================================================
REM WAIT FOR BACKEND
REM ============================================================

echo ============================================================
echo                WAITING FOR BACKEND
echo ============================================================
echo.

set /a BACKEND_ATTEMPTS=0

:WAIT_BACKEND

set /a BACKEND_ATTEMPTS+=1

curl.exe -s --max-time 2 http://%BACKEND_HOST%:%BACKEND_PORT%/health >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [JARVIS] BACKEND IS READY.
    goto BACKEND_READY
)

echo [JARVIS] Backend not ready... %BACKEND_ATTEMPTS%/60

if %BACKEND_ATTEMPTS% GEQ 60 (
    echo.
    echo ============================================================
    echo [ERROR] BACKEND FAILED TO START
    echo ============================================================
    echo.
    echo Check:
    echo %BACKEND_DIR%\backend_startup.log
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
echo                 BACKEND IS READY
echo ============================================================
echo.

echo [JARVIS] Health check successful.
echo.

REM ============================================================
REM CHECK IF GUI IS ALREADY RUNNING
REM ============================================================

echo ============================================================
echo                  CHECKING GUI
echo ============================================================
echo.

curl.exe -s --max-time 2 http://%GUI_HOST%:%GUI_PORT% >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [JARVIS] GUI is already running.
    goto GUI_READY
)

echo [JARVIS] GUI is not running.
echo.

REM ============================================================
REM START GUI
REM ============================================================

echo ============================================================
echo                   STARTING GUI
echo ============================================================
echo.

echo [JARVIS] GUI:
echo %GUI_DIR%
echo.

echo [JARVIS] Starting Vite...

start "JARVIS GUI" /D "%GUI_DIR%" cmd /c ^
"npm.cmd run dev -- --host %GUI_HOST% > gui_startup.log 2>&1"

echo [JARVIS] GUI process launched.
echo.

REM ============================================================
REM WAIT FOR GUI
REM ============================================================

echo ============================================================
echo                  WAITING FOR GUI
echo ============================================================
echo.

set /a GUI_ATTEMPTS=0

:WAIT_GUI

set /a GUI_ATTEMPTS+=1

curl.exe -s --max-time 2 http://%GUI_HOST%:%GUI_PORT% >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo.
    echo [JARVIS] GUI IS READY.
    goto GUI_READY
)

echo [JARVIS] GUI not ready... %GUI_ATTEMPTS%/60

if %GUI_ATTEMPTS% GEQ 60 (
    echo.
    echo ============================================================
    echo [ERROR] GUI FAILED TO START
    echo ============================================================
    echo.
    echo Check:
    echo %GUI_DIR%\gui_startup.log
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
echo                  JARVIS IS READY
echo ============================================================
echo.

echo [JARVIS] Backend:
echo http://%BACKEND_HOST%:%BACKEND_PORT%

echo.
echo [JARVIS] GUI:
echo http://%GUI_HOST%:%GUI_PORT%

echo.
echo [JARVIS] Opening JARVIS in browser...

start "" "http://%GUI_HOST%:%GUI_PORT%"

echo.
echo ============================================================
echo                 PROJECT JARVIS ONLINE
echo ============================================================
echo.

endlocal
exit /b 0