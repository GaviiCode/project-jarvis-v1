@echo off
setlocal

REM ============================================================
REM APRIL PORTABLE WAKE LISTENER LAUNCHER
REM ============================================================

set "APRIL_ROOT=%~dp0"
if "%APRIL_ROOT:~-1%"=="\" set "APRIL_ROOT=%APRIL_ROOT:~0,-1%"

set "APRIL_PYTHON=%APRIL_ROOT%\.venv\Scripts\python.exe"

echo.
echo ============================================================
echo                 APRIL WAKE LISTENER
echo ============================================================
echo.
echo [April] Project root:
echo %APRIL_ROOT%
echo.

if not exist "%APRIL_PYTHON%" (
    echo [ERROR] April's virtual environment was not found.
    echo [ERROR] Expected:
    echo %APRIL_PYTHON%
    echo.
    echo Run setup.ps1 first.
    pause
    exit /b 1
)

if not exist "%APRIL_ROOT%\wake_launcher.py" (
    echo [ERROR] wake_launcher.py was not found.
    pause
    exit /b 1
)

cd /d "%APRIL_ROOT%"
if errorlevel 1 (
    echo [ERROR] Could not access the April project directory.
    pause
    exit /b 1
)

echo [April] Starting wake listener with the project virtual environment...
echo.

"%APRIL_PYTHON%" "%APRIL_ROOT%\wake_launcher.py"

echo.
echo [April] Wake listener stopped.
echo.
pause
endlocal
