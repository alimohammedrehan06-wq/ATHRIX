@echo off
setlocal EnableExtensions
rem Roll back ATHRIX 2.0.0 to the previous app folder + pre-upgrade backup.
rem Usage: Rollback-ATHRIX.bat [backup-folder]
rem Without an argument the newest pre-upgrade backup is used.
set "VERSION=2.0.0"
set "DEST=%LOCALAPPDATA%\Programs\ATHRIX"
set "DATADIR=%LOCALAPPDATA%\ATHRIX"
set "LEGACYDIR=%LOCALAPPDATA%\PROJECT-K"
set "BACKUP=%~1"
set "STEP=finding backup"
title ATHRIX %VERSION% rollback
if defined BACKUP goto :have_backup
for /f "delims=" %%B in ('powershell -NoProfile -Command "Get-ChildItem '%DATADIR%\backups' -Directory -Filter 'pre-upgrade-*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty FullName"') do set "BACKUP=%%B"
if errorlevel 1 goto :fail
:have_backup
if not defined BACKUP goto :fail_nobackup
if not exist "%BACKUP%\BACKUP-README.txt" goto :fail_nobackup
echo Rolling back using backup: %BACKUP%
echo WARNING: this restores the database/settings from that backup.
echo Anything entered in ATHRIX after the backup will be lost.

set "STEP=stopping ATHRIX gracefully"
set "STOPPS=%DEST%\app\desktop\Stop-ATHRIX.ps1"
if not exist "%STOPPS%" set "STOPPS=%DEST%\app-previous\desktop\Stop-ATHRIX.ps1"
if not exist "%STOPPS%" goto :fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%STOPPS%" -Dest "%DEST%" -DataDirs "%DATADIR%;%LEGACYDIR%" -ForceAfterTimeout
if errorlevel 1 goto :fail

set "STEP=swapping previous app folder back"
if not exist "%DEST%\app-previous" goto :data_only
if exist "%DEST%\app-rollback-temp" rmdir /s /q "%DEST%\app-rollback-temp"
if errorlevel 1 goto :fail
if exist "%DEST%\app" move "%DEST%\app" "%DEST%\app-rollback-temp" >nul
if errorlevel 1 goto :fail
move "%DEST%\app-previous" "%DEST%\app" >nul
if errorlevel 1 goto :fail
if exist "%DEST%\app-rollback-temp" move "%DEST%\app-rollback-temp" "%DEST%\app-previous" >nul
if errorlevel 1 goto :fail
goto :restore_data
:data_only
echo No previous app folder found; restoring data only.
echo To roll back the app itself, reinstall the older ATHRIX zip afterwards.

:restore_data
set "STEP=restoring database and settings from backup"
if exist "%BACKUP%\athrix.db" copy /Y "%BACKUP%\athrix.db" "%DATADIR%\athrix.db" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\athrix.db-wal" copy /Y "%BACKUP%\athrix.db-wal" "%DATADIR%\athrix.db-wal" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\athrix.db-shm" copy /Y "%BACKUP%\athrix.db-shm" "%DATADIR%\athrix.db-shm" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\settings.env" copy /Y "%BACKUP%\settings.env" "%DATADIR%\settings.env" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\legacy-settings.env" if exist "%LEGACYDIR%" copy /Y "%BACKUP%\legacy-settings.env" "%LEGACYDIR%\settings.env" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\legacy-project-k.db" if exist "%LEGACYDIR%" copy /Y "%BACKUP%\legacy-project-k.db" "%LEGACYDIR%\project-k.db" >nul
if errorlevel 1 goto :fail
if exist "%BACKUP%\previous-version.txt" copy /Y "%BACKUP%\previous-version.txt" "%DEST%\version.txt" >nul
if errorlevel 1 goto :fail

set "STEP=restricting data folder permissions to your Windows user (icacls)"
icacls "%DATADIR%" /inheritance:r /grant:r "%USERDOMAIN%\%USERNAME%:(OI)(CI)F" >nul
if errorlevel 1 goto :fail

set "STEP=starting rolled-back ATHRIX and verifying it answers"
start "ATHRIX" "%DEST%\ATHRIX.bat"
if errorlevel 1 goto :fail
set "HEALTHPS=%DEST%\app\desktop\Test-ATHRIXHealth.ps1"
if exist "%HEALTHPS%" powershell -NoProfile -ExecutionPolicy Bypass -File "%HEALTHPS%" -DataDirs "%DATADIR%;%LEGACYDIR%" -TimeoutSeconds 30
if errorlevel 1 goto :fail
echo Rollback complete. Backup kept at: %BACKUP%
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 0

:fail_nobackup
echo.
echo ROLLBACK FAILED: no pre-upgrade backup found under %DATADIR%\backups
echo Pass a backup folder explicitly: Rollback-ATHRIX.bat "path\to\backup"
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 1

:fail
echo.
echo ROLLBACK FAILED at step: %STEP%
echo Backup is untouched at: %BACKUP%
if not "%ATHRIX_INSTALL_NO_PAUSE%"=="1" pause
exit /b 1
