@echo off
setlocal EnableExtensions DisableDelayedExpansion
title JARVIS INSTALLER

REM ============================================================
REM  JARVIS single-file installer
REM
REM  Put this file where JARVIS should live and double-click it.
REM  It creates a JARVIS folder next to itself, signs in to GitHub
REM  in your browser, downloads the project and runs its setup.
REM  Running it again updates and repairs the same folder.
REM ============================================================

set "HERE=%~dp0"
if "%HERE:~-1%"=="\" set "HERE=%HERE:~0,-1%"
set "TARGET=%HERE%\JARVIS"
set "WORK=%HERE%\JARVIS-download"
set "SYS=%SystemRoot%\System32"
set "PS=%SYS%\WindowsPowerShell\v1.0\powershell.exe"

set "REPOSITORY=https://github.com/GaviiCode/project-jarvis-v1.git"
if defined JARVIS_REPOSITORY set "REPOSITORY=%JARVIS_REPOSITORY%"

REM Official portable Git for Windows, pinned to one version and checksum.
set "GIT_URL=https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip"
set "GIT_SHA=e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28"
if defined JARVIS_GIT_URL set "GIT_URL=%JARVIS_GIT_URL%"

echo.
echo ============================================================
echo                     JARVIS INSTALLER
echo ============================================================
echo.
echo JARVIS will be installed in:
echo   "%TARGET%"
echo.

REM ------------------------------------------------------------
REM  Check this PC and location
REM ------------------------------------------------------------

if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" (
    set "PROBLEM=JARVIS needs 64-bit Windows 10 or 11 on an Intel or AMD processor."
    goto FAILED
)
if not exist "%SYS%\curl.exe" goto OLD_WINDOWS
if not exist "%SYS%\tar.exe" goto OLD_WINDOWS

if not "%HERE:~0,2%"=="\\" goto LOCAL_DRIVE
set "PROBLEM=Copy this file to a folder on this PC. Network folders are not supported."
goto FAILED
:LOCAL_DRIVE

if "%HERE:OneDrive=%"=="%HERE%" goto NOT_ONEDRIVE
set "PROBLEM=This folder syncs with OneDrive. Move this file elsewhere, such as C:\Apps, and try again."
goto FAILED
:NOT_ONEDRIVE

if exist "%TARGET%\.venv\Scripts\python.exe" goto SPACE_OK
"%PS%" -NoProfile -Command "if ((New-Object IO.DriveInfo ($env:HERE.Substring(0,1))).AvailableFreeSpace -lt 13GB) { exit 1 }"
if not errorlevel 1 goto SPACE_OK
set "PROBLEM=This drive needs at least 13 GB of free space. Move this file to another drive and try again."
goto FAILED
:SPACE_OK

if not exist "%TARGET%" goto TARGET_OK
if exist "%TARGET%\.git" goto TARGET_OK
set "PROBLEM=A JARVIS folder that this installer did not make is already here. Rename it and try again."
goto FAILED
:TARGET_OK

REM ------------------------------------------------------------
REM  Find Git, or download a private copy
REM ------------------------------------------------------------

set "GIT="
set "GIT_IS_NEW="
for %%G in (git.exe) do set "GIT=%%~$PATH:G"
if defined GIT goto GIT_READY

set "GIT=%TARGET%\.runtime\git\cmd\git.exe"
if exist "%GIT%" goto GIT_READY

set "GIT=%WORK%\git\cmd\git.exe"
set "GIT_IS_NEW=1"
if exist "%GIT%" goto GIT_READY

echo [1/3] Downloading Git...
if not exist "%WORK%" mkdir "%WORK%"
if not exist "%WORK%" (
    set "PROBLEM=This folder cannot be written to. Move this file to another folder and try again."
    goto FAILED
)

set "ZIP=%WORK%\git.zip"
set /a TRY=0
:DOWNLOAD_GIT
set /a TRY+=1
"%SYS%\curl.exe" --fail --location --progress-bar --connect-timeout 30 --speed-limit 1000 --speed-time 60 --continue-at - --output "%ZIP%" "%GIT_URL%"
if not errorlevel 1 goto CHECK_GIT
REM 22: the server refused to resume, so start the download over.
if "%ERRORLEVEL%"=="22" if exist "%ZIP%" del "%ZIP%"
if %TRY% GEQ 5 (
    set "PROBLEM=Git could not be downloaded. Check the internet connection and run this file again."
    goto FAILED
)
echo Download interrupted. Retrying...
"%SYS%\timeout.exe" /t 3 /nobreak >nul 2>&1
goto DOWNLOAD_GIT

:CHECK_GIT
"%PS%" -NoProfile -Command "if ((Get-FileHash -LiteralPath $env:ZIP -Algorithm SHA256).Hash -ne $env:GIT_SHA) { exit 1 }"
if not errorlevel 1 goto UNPACK_GIT
del "%ZIP%"
set "PROBLEM=The Git download was damaged, so it was not used. Run this file again."
goto FAILED

:UNPACK_GIT
REM tar cannot open paths with non-English letters, so use relative names.
pushd "%WORK%"
if not exist unpack mkdir unpack
"%SYS%\tar.exe" -xf git.zip -C unpack
set "UNPACK_RESULT=%ERRORLEVEL%"
popd
if not "%UNPACK_RESULT%"=="0" (
    set "PROBLEM=Git could not be unpacked. Run this file again."
    goto FAILED
)
move "%WORK%\unpack" "%WORK%\git" >nul
if not exist "%GIT%" (
    set "PROBLEM=Git was unpacked, but it is incomplete. Delete the JARVIS-download folder and try again."
    goto FAILED
)

:GIT_READY

REM ------------------------------------------------------------
REM  Download or update JARVIS
REM ------------------------------------------------------------

if exist "%TARGET%\.git" goto UPDATE
echo.
echo [2/3] Downloading JARVIS...
echo If a GitHub window opens, sign in with an account that was invited to JARVIS.
echo.
"%GIT%" clone "%REPOSITORY%" "%TARGET%"
if not errorlevel 1 goto DOWNLOADED
set "PROBLEM=JARVIS could not be downloaded. Check that your GitHub account was invited to the project."
goto FAILED

:UPDATE
echo.
echo [2/3] Updating JARVIS...
"%GIT%" -C "%TARGET%" pull --ff-only
if errorlevel 1 (
    echo.
    echo [WARNING] The update was skipped. Continuing with the version already here.
)

:DOWNLOADED
if not exist "%TARGET%\setup.bat" (
    set "PROBLEM=The JARVIS folder is incomplete. Rename it and run this file again."
    goto FAILED
)

REM Hand the private Git to setup so it is not downloaded twice.
if not defined GIT_IS_NEW goto RUN_SETUP
if exist "%TARGET%\.runtime\git" goto RUN_SETUP
if not exist "%TARGET%\.runtime" mkdir "%TARGET%\.runtime"
move "%WORK%\git" "%TARGET%\.runtime\git" >nul
if errorlevel 1 goto RUN_SETUP
del "%WORK%\git.zip" >nul 2>&1
rd "%WORK%" >nul 2>&1

REM ------------------------------------------------------------
REM  Run the project's own setup
REM ------------------------------------------------------------

:RUN_SETUP
echo.
echo [3/3] Setting up JARVIS. This can take 20 minutes or more.
echo.
call "%TARGET%\setup.bat"
exit /b %ERRORLEVEL%

:OLD_WINDOWS
set "PROBLEM=This version of Windows is too old. Install the latest Windows updates and try again."

:FAILED
echo.
echo [ERROR] %PROBLEM%
echo.
pause
exit /b 1
