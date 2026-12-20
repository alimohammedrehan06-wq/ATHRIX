@echo off
setlocal EnableExtensions
rem ATHRIX 2.0.0 developer run (source checkout). For normal use, run
rem desktop\Install-ATHRIX.bat instead - it needs no system Python.
set "VERSION=2.0.0"
cd /d %~dp0
if errorlevel 1 goto :fail_cd
title ATHRIX %VERSION% (dev)
set "STEP=checking Python"
set "PYLAUNCHER="
where py >nul 2>nul
if not errorlevel 1 set "PYLAUNCHER=py -3.12"
if defined PYLAUNCHER %PYLAUNCHER% -c "import sys" >nul 2>nul
if errorlevel 1 set "PYLAUNCHER="
if not defined PYLAUNCHER where python >nul 2>nul
if not defined PYLAUNCHER if errorlevel 1 goto :fail_python
if not defined PYLAUNCHER set "PYLAUNCHER=python"
%PYLAUNCHER% -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 goto :fail_python_version
for /f "tokens=*" %%V in ('%PYLAUNCHER% --version') do echo Using %%V
if errorlevel 1 goto :fail

set "STEP=creating virtual environment"
if not exist ".venv\Scripts\python.exe" %PYLAUNCHER% -m venv .venv
if errorlevel 1 goto :fail
if not exist ".venv\Scripts\python.exe" goto :fail

set "STEP=checking dependencies"
rem Reinstall only when requirements.txt changed (SHA256 stamp), not every run.
set "REQHASH="
for /f "tokens=1" %%H in ('powershell -NoProfile -Command "(Get-FileHash 'requirements.txt' -Algorithm SHA256).Hash"') do set "REQHASH=%%H"
if errorlevel 1 goto :fail
if not defined REQHASH goto :fail
set "STAMPHASH="
if exist ".venv\.athrix-deps.sha256" set /p STAMPHASH=<".venv\.athrix-deps.sha256"
if "%REQHASH%"=="%STAMPHASH%" goto :deps_ready
echo Installing ATHRIX %VERSION% dependencies (requirements changed)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto :fail_deps
> ".venv\.athrix-deps.sha256" echo %REQHASH%
if errorlevel 1 goto :fail
:deps_ready
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, pydantic"
if errorlevel 1 goto :fail_deps

set "STEP=checking port"
if not defined ATHRIX_PORT set "ATHRIX_PORT=8000"
".venv\Scripts\python.exe" -c "import os,socket,sys; p=int(os.environ['ATHRIX_PORT']); s=socket.socket(); s.bind(('127.0.0.1',p)); s.close()" 2>nul
if errorlevel 1 goto :fail_port
echo ATHRIX %VERSION% local (SQLite: athrix.db unless ATHRIX_DB_PATH is set)
echo Open http://127.0.0.1:%ATHRIX_PORT%  - Ctrl+C stops it.
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port %ATHRIX_PORT%
if errorlevel 1 goto :fail_run
exit /b 0

:fail_cd
echo FAILED: could not change to the ATHRIX folder.
pause
exit /b 1
:fail_python
echo FAILED: Python was not found on PATH.
echo Install Python 3.12 from https://www.python.org/downloads/ (tick
echo "Add python.exe to PATH"), or use desktop\Install-ATHRIX.bat which
echo bundles its own checksum-verified Python runtime.
pause
exit /b 1
:fail_python_version
echo FAILED: ATHRIX %VERSION% needs Python 3.11 or newer (3.12 recommended).
%PYLAUNCHER% --version
pause
exit /b 1
:fail_deps
echo FAILED: dependency install/import failed. Check internet, then delete
echo the .venv folder and run run.bat again.
pause
exit /b 1
:fail_port
echo FAILED: port %ATHRIX_PORT% is already in use (ATHRIX desktop may be
echo running). Close that program, or set another port first, e.g.:
echo   set ATHRIX_PORT=8765
echo   run.bat
pause
exit /b 1
:fail_run
echo ATHRIX %VERSION% stopped with an error. See the message above.
pause
exit /b 1
:fail
echo FAILED at step: %STEP%
pause
exit /b 1
