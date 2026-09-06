@echo off
setlocal EnableExtensions EnableDelayedExpansion

title PROJECT JARVIS LAUNCHER

echo.
echo ============================================================
echo                    PROJECT JARVIS
echo ============================================================
echo.

REM ============================================================
REM PORTABLE PROJECT PATHS
REM ============================================================

REM %~dp0 = directory containing this BAT file
set "JARVIS_ROOT=%~dp0"

REM Remove trailing backslash
if "%JARVIS_ROOT:~-1%"=="\" set "JARVIS_ROOT=%JARVIS_ROOT:~0,-1%"
REM GUI is expected to be beside the JARVIS folder
set "BACKEND_DIR=%JARVIS_ROOT%"
set "GUI_DIR=%JARVIS_ROOT%\..\holo-listener-aid"
REM Normalize GUI path
for %%I in ("%GUI_DIR%") do set "GUI_DIR=%%~fI"

REM Use the project's virtual environment Python
set "PYTHON_EXE=%BACKEND_DIR%\.venv\Scripts\python.exe"
REM ============================================================
REM CONFIGURATION
REM ============================================================

set "BACKEND_HOST=127.0.0.1"
set "BACKEND_PORT=8000"

set "GUI_HOST=127.0.0.1"
set "GUI_PORT=8080"

REM ============================================================
REM CHECK DIRECTORIES / RUNTIMES
REM ============================================================

echo [JARVIS] Project root:
echo %BACKEND_DIR%
echo.

echo [JARVIS] GUI directory:
echo %GUI_DIR%
echo.

echo [JARVIS] Python:
echo %PYTHON_EXE%
echo.

echo [JARVIS] Checking directories and runtime...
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
echo [ERROR] Expected the GUI to be located beside the JARVIS folder.
echo.
pause
exit /b 1
)

if not exist "%PYTHON_EXE%" (
echo [ERROR] JARVIS virtual environment Python was not found:
echo %PYTHON_EXE%
echo.
echo [ERROR] Create the virtual environment and install requirements first.
echo.
pause
exit /b 1
)

echo [JARVIS] Backend directory OK.
echo [JARVIS] GUI directory OK.
echo [JARVIS] Virtual environment Python OK.
echo.

REM ============================================================
REM CHECK BACKEND
REM ============================================================

echo ============================================================
echo                    CHECKING BACKEND
echo ============================================================
echo.

curl.exe -s --max-time 2 ^
-o NUL ^
http://%BACKEND_HOST%:%BACKEND_PORT%/health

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

echo [BACKEND] Python:
echo %PYTHON_EXE%
echo.

echo [BACKEND] Starting FastAPI / Uvicorn...
echo.

start "JARVIS BACKEND" /D "%BACKEND_DIR%" cmd /k ^
""%PYTHON_EXE%" -m uvicorn api.server:app --host %BACKEND_HOST% --port %BACKEND_PORT%"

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
-o NUL ^
http://%BACKEND_HOST%:%BACKEND_PORT%/health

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
-o NUL ^
http://%GUI_HOST%:%GUI_PORT%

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
"npm.cmd run dev -- --host %GUI_HOST% --port %GUI_PORT%"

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
-o NUL ^
http://%GUI_HOST%:%GUI_PORT%

if %ERRORLEVEL% EQU 0 (
echo.
echo [GUI] GUI IS READY.
goto GUI_READY
)

echo [GUI] Waiting... !GUI_ATTEMPTS!/60

if !GUI_ATTEMPTS! GEQ 60 (
echo.
echo ============================================================
echo                 GUI FAILED TO START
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
echo Voice system initialized by the backend.
echo.

REM ============================================================
REM OPEN GUI
REM ============================================================

echo ============================================================
echo                  OPENING JARVIS GUI
echo ============================================================
echo.

start "" "http://%GUI_HOST%:%GUI_PORT%"

echo [JARVIS] GUI opened.
echo.

REM ============================================================
REM WAIT FOR GUI/BACKEND TO FULLY SETTLE
REM ============================================================

echo ============================================================
echo              WAITING FOR JARVIS TO INITIALIZE
echo ============================================================
echo.

echo [JARVIS] Allowing voice system to initialize...
timeout /t 3 /nobreak >nul

echo [JARVIS] Initialization wait complete.
echo.

REM ============================================================
REM AUTOMATICALLY WAKE JARVIS
REM ============================================================

echo ============================================================
echo                 AUTOMATIC JARVIS WAKE
echo ============================================================
echo.

echo [JARVIS] Sending automatic wake command...
echo.

curl.exe -s --max-time 30 ^
-X POST ^
-H "Content-Type: application/json" ^
http://%BACKEND_HOST%:%BACKEND_PORT%/voice/wake ^
-o NUL

if %ERRORLEVEL% EQU 0 (
echo.
echo [JARVIS] Automatic wake command sent successfully.
echo [JARVIS] JARVIS should now be AWAKE.
echo.
) else (
echo.
echo [JARVIS] WARNING: Automatic wake command failed.
echo.
echo [JARVIS] The backend may still be initializing.
echo.
)

REM ============================================================
REM VERIFY JARVIS STATE
REM ============================================================

echo ============================================================
echo                 VERIFYING JARVIS STATE
echo ============================================================
echo.

timeout /t 2 /nobreak >nul

curl.exe -s --max-time 5 ^
http://%BACKEND_HOST%:%BACKEND_PORT%/voice/status

echo.
echo.

REM ============================================================
REM FINISHED
REM ============================================================

echo ============================================================
echo                  PROJECT JARVIS ONLINE
echo ============================================================
echo.

echo [JARVIS] Backend : ONLINE
echo [JARVIS] GUI     : ONLINE
echo [JARVIS] Voice   : INITIALIZED
echo [JARVIS] Wake    : AUTOMATIC
echo.

echo ============================================================
echo              JARVIS IS READY FOR COMMANDS
echo ============================================================
echo.

echo You do NOT need to say "Jarvis" to wake it.
echo JARVIS has been automatically awakened.
echo.

echo [JARVIS] Launcher finished.
echo Backend and GUI are running in their own windows.
echo.

endlocal
exit /b 0
