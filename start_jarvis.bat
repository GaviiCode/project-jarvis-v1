@echo off
setlocal EnableExtensions DisableDelayedExpansion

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
set "BACKEND_DIR=%JARVIS_ROOT%"
set "PYTHON_EXE=%BACKEND_DIR%\.venv\Scripts\python.exe"

REM ============================================================
REM CONFIGURATION
REM ============================================================

set "BACKEND_HOST=127.0.0.1"
set "BACKEND_PORT=8000"

set "GUI_HOST=127.0.0.1"
set "GUI_PORT=8080"

REM ============================================================
REM CHECK THAT THIS LAUNCHER IS IN THE JARVIS FOLDER
REM ============================================================

REM Paths can contain brackets or an ampersand, so always quote them.
echo [JARVIS] Project root:
echo "%BACKEND_DIR%"
echo.

if not exist "%BACKEND_DIR%\setup.bat" goto WRONG_FOLDER
if not exist "%BACKEND_DIR%\setup.ps1" goto WRONG_FOLDER
if not exist "%BACKEND_DIR%\scripts\ensure_gui.ps1" goto WRONG_FOLDER
if not exist "%BACKEND_DIR%\api\server.py" goto WRONG_FOLDER

REM ============================================================
REM CHECK PYTHON
REM ============================================================

if exist "%PYTHON_EXE%" goto PYTHON_OK

echo Setup has not finished in this folder. Opening JARVIS Setup...
call "%BACKEND_DIR%\setup.bat"
exit /b 1

:PYTHON_OK

REM ============================================================
REM FIND THE GUI AND NODE
REM ============================================================

set "PATH_FILE=%JARVIS_ROOT%\.runtime\jarvis-paths.env"
set "ORIGINAL_GUI_ROOT=%JARVIS_GUI_ROOT%"

REM Load the custom GUI path recorded by setup.ps1, if any.
if exist "%PATH_FILE%" (
for /f "usebackq tokens=1,* delims==" %%A in ("%PATH_FILE%") do set "%%A=%%B"
)

REM Ignore a recorded path that is not on this PC, such as in a copied folder.
if not exist "%JARVIS_GUI_ROOT%\package.json" set "JARVIS_GUI_ROOT=%ORIGINAL_GUI_ROOT%"

set "GUI_DIR=%JARVIS_ROOT%\.dependencies\gui"
if defined JARVIS_GUI_ROOT set "GUI_DIR=%JARVIS_GUI_ROOT%"

REM Use the project-local Node runtime when setup had to download one.
if not defined JARVIS_NODE_HOME (
for /d %%D in ("%JARVIS_ROOT%\.runtime\node-*") do if exist "%%~fD\npx.cmd" set "JARVIS_NODE_HOME=%%~fD"
)

if defined JARVIS_NODE_HOME if exist "%JARVIS_NODE_HOME%\npx.cmd" (
set "PATH=%JARVIS_NODE_HOME%;%PATH%"
)

echo [JARVIS] Backend directory OK.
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
echo "%BACKEND_DIR%"
echo.

echo [BACKEND] Python:
echo "%PYTHON_EXE%"
echo.

echo [BACKEND] Starting FastAPI / Uvicorn...
echo.

REM keep_running.py starts the backend again if it ever crashes or freezes.
REM /D sets the folder, so a relative path avoids quoting problems.
start "JARVIS BACKEND" /D "%BACKEND_DIR%" cmd /k ^
".venv\Scripts\python.exe scripts\keep_running.py api.server:app --host %BACKEND_HOST% --port %BACKEND_PORT%"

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

echo [BACKEND] Waiting... %BACKEND_ATTEMPTS%/60

if %BACKEND_ATTEMPTS% GEQ 60 (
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
REM PREPARE GUI
REM
REM JARVIS works by voice without the GUI, so any GUI problem from
REM here on goes to NO_GUI and the launcher carries on.
REM ============================================================

if exist "%GUI_DIR%\package.json" goto GUI_SOURCE_OK

echo [GUI] GUI source is missing. Downloading it automatically...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%BACKEND_DIR%\scripts\ensure_gui.ps1" -ProjectRoot "%BACKEND_DIR%"
REM PowerShell can fail with a negative code, which "if errorlevel 1" misses.
set "GUI_RESULT=%ERRORLEVEL%"
set "GUI_PROBLEM=The GUI could not be downloaded. Check the internet connection."
if not "%GUI_RESULT%"=="0" goto NO_GUI

if exist "%PATH_FILE%" (
for /f "usebackq tokens=1,* delims==" %%A in ("%PATH_FILE%") do set "%%A=%%B"
)
if defined JARVIS_GUI_ROOT set "GUI_DIR=%JARVIS_GUI_ROOT%"
if not exist "%GUI_DIR%\package.json" goto NO_GUI

:GUI_SOURCE_OK

set "GUI_PROBLEM=Node.js was not found, and the GUI needs it."
where.exe npm.cmd >nul 2>&1
if errorlevel 1 goto NO_GUI

REM Install GUI dependencies automatically on a fresh checkout.
if exist "%GUI_DIR%\node_modules\.package-lock.json" goto GUI_PACKAGES_OK

echo [GUI] GUI dependencies are missing. Installing them automatically...
REM "npm ci" keeps the lockfile unchanged, so later GUI updates still work.
set "NPM_COMMAND=install"
if exist "%GUI_DIR%\package-lock.json" set "NPM_COMMAND=ci"
pushd "%GUI_DIR%"
call npm.cmd %NPM_COMMAND% --no-audit --no-fund
set "GUI_RESULT=%ERRORLEVEL%"
popd
set "GUI_PROBLEM=The GUI packages could not be installed. Check the internet connection."
if not "%GUI_RESULT%"=="0" goto NO_GUI
echo [GUI] GUI dependencies installed.

:GUI_PACKAGES_OK

REM ============================================================
REM START GUI
REM ============================================================

echo ============================================================
echo                     STARTING GUI
echo ============================================================
echo.

echo [GUI] Directory:
echo "%GUI_DIR%"
echo.

echo [GUI] Starting Vite...
echo.

REM npm's launchers break in folders with an ampersand, so start Vite directly there.
set "GUI_COMMAND=npm.cmd run dev -- --host %GUI_HOST% --port %GUI_PORT%"
if not "%GUI_DIR:&=%"=="%GUI_DIR%" set "GUI_COMMAND=node.exe node_modules\vite\bin\vite.js dev --host %GUI_HOST% --port %GUI_PORT%"
REM Keep the GUI's server on this PC only, so Windows Firewall has nothing to ask.
set NODE_OPTIONS=%NODE_OPTIONS% --require="%BACKEND_DIR:\=/%/scripts/local_only.cjs"
start "JARVIS GUI" /D "%GUI_DIR%" cmd /k "%GUI_COMMAND%"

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

echo [GUI] Waiting... %GUI_ATTEMPTS%/60

set "GUI_PROBLEM=The GUI did not start. The JARVIS GUI window shows the error."
if %GUI_ATTEMPTS% GEQ 60 goto NO_GUI

timeout /t 1 /nobreak >nul

goto WAIT_GUI

REM ============================================================
REM CONTINUE WITHOUT GUI
REM ============================================================

:NO_GUI

set "GUI_STATUS=NOT RUNNING (voice still works)"

echo.
echo ============================================================
echo               CONTINUING WITHOUT THE GUI
echo ============================================================
echo.
echo [WARNING] %GUI_PROBLEM%
echo You can still talk to JARVIS. To repair the GUI, open JARVIS Setup on
echo the desktop and choose Repair.
echo.

goto WAKE_JARVIS

REM ============================================================
REM GUI READY
REM ============================================================

:GUI_READY

set "GUI_STATUS=ONLINE"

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

:WAKE_JARVIS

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
echo [JARVIS] GUI     : %GUI_STATUS%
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
echo Keep the other JARVIS windows open while you use it.
echo.

endlocal
exit /b 0

REM ============================================================
REM STARTUP PROBLEMS
REM ============================================================

:WRONG_FOLDER
echo [ERROR] This launcher is not inside a complete JARVIS folder.
echo.
echo Start JARVIS with the JARVIS desktop shortcut, or open the folder where
echo JARVIS was installed and run start_jarvis.bat there.
echo Do not copy start_jarvis.bat to another folder. It needs the files beside it.
echo.
pause
exit /b 1
