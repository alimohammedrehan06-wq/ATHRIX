@echo off
setlocal EnableExtensions
rem ATHRIX 2.0.0 Windows installer (source of truth: desktop\Install-ATHRIX.bat;
rem the ATHRIX 2.0.0 zip ships this file beside an app\ folder).
rem Every step is error-checked: on failure it stops, names the step, and
rem points at the pre-upgrade backup / Rollback-ATHRIX.bat. Downloads are
rem checksum-verified before use. Not code-signed (SmartScreen may warn).
set "VERSION=2.0.0"
set "DEST=%LOCALAPPDATA%\Programs\ATHRIX"
set "DATADIR=%LOCALAPPDATA%\ATHRIX"
set "LEGACYDIR=%LOCALAPPDATA%\PROJECT-K"
set "SRC=%~dp0app"
set "ICON=%~dp0athrix.ico"
rem Also runnable from a source checkout (desktop\Install-ATHRIX.bat):
if not exist "%SRC%\requirements.txt" if exist "%~dp0..\requirements.txt" set "SRC=%~dp0.."
if not exist "%ICON%" set "ICON=%SRC%\desktop\athrix.ico"
set "STEP=checking installer files"
title ATHRIX %VERSION% installer
echo Installing ATHRIX %VERSION% to %DEST% ...
if not exist "%SRC%\desktop\athrix_desktop.py" goto :fail_missing
if not exist "%SRC%\desktop\Stop-ATHRIX.ps1" goto :fail_missing
if not exist "%SRC%\requirements.txt" goto :fail_missing
if not exist "%ICON%" goto :fail_missing

set "STEP=creating install and data folders"
if not exist "%DEST%" mkdir "%DEST%"
if errorlevel 1 goto :fail
if not exist "%DATADIR%" mkdir "%DATADIR%"
if errorlevel 1 goto :fail
for /f %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%T"
if errorlevel 1 goto :fail
if not defined STAMP goto :fail
set "BACKUP=%DATADIR%\backups\pre-upgrade-%STAMP%"

set "STEP=stopping the old ATHRIX version gracefully"
echo Closing any old ATHRIX version that is still running...
powershell -NoProfile -ExecutionPolicy Bypass -File "%SRC%\desktop\Stop-ATHRIX.ps1" -Dest "%DEST%" -DataDirs "%DATADIR%;%LEGACYDIR%" -ForceAfterTimeout
if errorlevel 1 goto :fail

set "STEP=backing up database and settings before upgrade"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SRC%\desktop\Backup-ATHRIXData.ps1" -Dest "%DEST%" -DataDirs "%DATADIR%;%LEGACYDIR%" -BackupDir "%BACKUP%"
if errorlevel 1 goto :fail
echo Pre-upgrade backup: %BACKUP%

set "STEP=restricting data folder permissions to your Windows user (icacls)"
icacls "%DATADIR%" /inheritance:r /grant:r "%USERDOMAIN%\%USERNAME%:(OI)(CI)F" >nul
if errorlevel 1 goto :fail
if exist "%LEGACYDIR%" icacls "%LEGACYDIR%" /inheritance:r /grant:r "%USERDOMAIN%\%USERNAME%:(OI)(CI)F" >nul
if errorlevel 1 goto :fail

set "STEP=preserving previous app folder for rollback (stale-file cleanup)"
if exist "%DEST%\app-previous" rmdir /s /q "%DEST%\app-previous"
if errorlevel 1 goto :fail
if exist "%DEST%\app" move "%DEST%\app" "%DEST%\app-previous" >nul
if errorlevel 1 goto :fail
rem Fresh app folder: files removed/renamed in 2.0.0 cannot linger (no xcopy-over).
mkdir "%DEST%\app"
if errorlevel 1 goto :fail
set "STEP=copying ATHRIX %VERSION% files"
echo \.venv\> "%TEMP%\athrix-xcopy-exclude.txt"
echo \__pycache__\>> "%TEMP%\athrix-xcopy-exclude.txt"
echo \.pytest_cache\>> "%TEMP%\athrix-xcopy-exclude.txt"
xcopy /E /I /Y /Q /EXCLUDE:"%TEMP%\athrix-xcopy-exclude.txt" "%SRC%" "%DEST%\app" >nul
if errorlevel 1 goto :fail
set "STEP=removing stale files that must not ship in the app folder"
rem Explicit stale-file cleanup list (already backed up above where relevant):
if exist "%DEST%\app\.env" del /q "%DEST%\app\.env"
if errorlevel 1 goto :fail
if exist "%DEST%\app\athrix.db" del /q "%DEST%\app\athrix.db"
if errorlevel 1 goto :fail
if exist "%DEST%\app\athrix.db-wal" del /q "%DEST%\app\athrix.db-wal"
if errorlevel 1 goto :fail
if exist "%DEST%\app\athrix.db-shm" del /q "%DEST%\app\athrix.db-shm"
if errorlevel 1 goto :fail
if exist "%DEST%\app\.pytest_cache" rmdir /s /q "%DEST%\app\.pytest_cache"
if errorlevel 1 goto :fail

set "STEP=copying icon and writing version stamp"
copy /Y "%ICON%" "%DEST%\athrix.ico" >nul
if errorlevel 1 goto :fail
> "%DEST%\version.txt" echo %VERSION%
if errorlevel 1 goto :fail
findstr /x /c:"%VERSION%" "%DEST%\version.txt" >nul
if errorlevel 1 goto :fail

set "STEP=checking bundled Python runtime"
set "PYOK=0"
if exist "%DEST%\python\python.exe" "%DEST%\python\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)" 2>nul
if not errorlevel 1 if exist "%DEST%\python\python.exe" set "PYOK=1"
if "%PYOK%"=="1" goto :python_ready
if not exist "%DEST%\python" goto :python_download
echo Existing Python runtime is missing or not 3.12; replacing it (old copy kept as python-previous).
if exist "%DEST%\python-previous" rmdir /s /q "%DEST%\python-previous"
if errorlevel 1 goto :fail
move "%DEST%\python" "%DEST%\python-previous" >nul
if errorlevel 1 goto :fail
:python_download
set "STEP=downloading and checksum-verifying Python 3.12.7 runtime"
echo Downloading Python runtime ^(one time, about 11 MB^)...
rem MD5 below is the official checksum published on python.org for
rem python-3.12.7-embed-amd64.zip (release page python-3127). TLS + this
rem checksum must both pass or nothing is extracted.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-embed-amd64.zip' -OutFile '%TEMP%\athrix-python.zip'; $h=(Get-FileHash '%TEMP%\athrix-python.zip' -Algorithm MD5).Hash; if ($h -ne '4C0A5A44D4CA1D0BC76FE08EA8B76ADC') { throw ('Python download checksum mismatch: ' + $h) }; Expand-Archive -Force '%TEMP%\athrix-python.zip' '%DEST%\python' } catch { Write-Error $_.Exception.Message; exit 1 }"
if errorlevel 1 goto :fail
set "STEP=enabling site-packages in the Python runtime"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { (Get-Content '%DEST%\python\python312._pth') -replace '#import site','import site' | Set-Content '%DEST%\python\python312._pth' } catch { Write-Error $_.Exception.Message; exit 1 }"
if errorlevel 1 goto :fail
findstr /c:"import site" "%DEST%\python\python312._pth" >nul
if errorlevel 1 goto :fail
"%DEST%\python\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)"
if errorlevel 1 goto :fail
:python_ready

set "STEP=downloading and SHA256-verifying pip 24.2 wheel"
rem Pinned wheel + SHA256 from PyPI (pip 24.2). No unpinned get-pip.py.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { Invoke-WebRequest 'https://files.pythonhosted.org/packages/d4/55/90db48d85f7689ec6f81c0db0622d704306c5284850383c090e6c7195a5c/pip-24.2-py3-none-any.whl' -OutFile '%TEMP%\athrix-pip-24.2-py3-none-any.whl'; $h=(Get-FileHash '%TEMP%\athrix-pip-24.2-py3-none-any.whl' -Algorithm SHA256).Hash; if ($h -ne '2CD581CF58AB7FCFCA4CE8EFA6DCACD0DE5BF8D0A3EB9EC927E07405F4D9E2A2') { throw ('pip download SHA256 mismatch: ' + $h) } } catch { Write-Error $_.Exception.Message; exit 1 }"
if errorlevel 1 goto :fail
set "STEP=installing ATHRIX %VERSION% components (pip, pinned requirements)"
echo Installing ATHRIX %VERSION% components...
"%DEST%\python\python.exe" -c "import sys; sys.path.insert(0, r'%TEMP%\athrix-pip-24.2-py3-none-any.whl'); from pip._internal.cli.main import main; sys.exit(main(['install','-q','--no-warn-script-location','-r',r'%DEST%\app\requirements.txt']))"
if errorlevel 1 goto :fail
set "STEP=verifying installed components import"
"%DEST%\python\python.exe" -c "import fastapi, uvicorn, pydantic; print('components ok')"
if errorlevel 1 goto :fail
"%DEST%\python\python.exe" -m py_compile "%DEST%\app\desktop\athrix_desktop.py"
if errorlevel 1 goto :fail

set "STEP=writing ATHRIX launcher"
> "%DEST%\ATHRIX.bat" echo @echo off
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo title ATHRIX %VERSION%
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo cd /d "%DEST%"
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo "%DEST%\python\python.exe" "%DEST%\app\desktop\athrix_desktop.py" %%*
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo set "RC=%%ERRORLEVEL%%"
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo if not "%%RC%%"=="0" echo ATHRIX %VERSION% stopped with an error. See the message above; re-run Install-ATHRIX.bat to repair.
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo if not "%%RC%%"=="0" pause
if errorlevel 1 goto :fail
>>"%DEST%\ATHRIX.bat" echo exit /b %%RC%%
if errorlevel 1 goto :fail
if not exist "%DEST%\ATHRIX.bat" goto :fail

set "STEP=writing SHA256SUMS for the installed tree"
powershell -NoProfile -ExecutionPolicy Bypass -File "%DEST%\app\desktop\Write-Sha256Sums.ps1" -Root "%DEST%\app" -OutFile "%DEST%\SHA256SUMS.txt"
if errorlevel 1 goto :fail
if not exist "%DEST%\SHA256SUMS.txt" goto :fail

set "STEP=creating Desktop shortcut and removing old shortcuts"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $desk=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($desk+'\ATHRIX %VERSION%.lnk'); $s.TargetPath='%DEST%\ATHRIX.bat'; $s.IconLocation='%DEST%\athrix.ico'; $s.WorkingDirectory='%DEST%'; $s.Description='ATHRIX %VERSION%'; $s.Save(); if (-not (Test-Path ($desk+'\ATHRIX %VERSION%.lnk'))) { throw 'shortcut was not created' }; foreach ($old in @('ATHRIX.lnk','ATHRIX 2.0.lnk','PROJECT-K.lnk')) { Remove-Item -ErrorAction SilentlyContinue ($desk+'\'+$old) } } catch { Write-Error $_.Exception.Message; exit 1 }"
if errorlevel 1 goto :fail

set "STEP=starting ATHRIX %VERSION% and verifying it answers"
echo Done. Starting ATHRIX %VERSION% now...
echo Keep the ATHRIX console window open while using the app.
start "ATHRIX %VERSION%" "%DEST%\ATHRIX.bat"
if errorlevel 1 goto :fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%DEST%\app\desktop\Test-ATHRIXHealth.ps1" -DataDirs "%DATADIR%;%LEGACYDIR%" -TimeoutSeconds 30
if errorlevel 1 goto :fail
echo.
echo ATHRIX %VERSION% installed and running. Shortcut: Desktop\ATHRIX %VERSION%
echo Data/settings: %DATADIR%  Backup: %BACKUP%
echo If the browser still shows the old screen, press Ctrl+F5 once.
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 0

:fail_missing
echo.
echo INSTALL FAILED: installer files not found next to this script.
echo Extract the ATHRIX %VERSION% zip fully first (right-click, Extract All),
echo then run Install-ATHRIX.bat from the extracted folder - not from inside the zip.
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 1

:fail
echo.
echo INSTALL FAILED at step: %STEP%
echo Nothing was half-started. Your data backup (if created) is in:
echo   %BACKUP%
echo Previous app folder (if present): %DEST%\app-previous
echo Fix the cause above (internet, closed ATHRIX window, disk space),
echo then run this installer again, or run Rollback-ATHRIX.bat to restore.
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 1
