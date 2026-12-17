@echo off
setlocal
title ATHRIX installer
set "DEST=%LOCALAPPDATA%\Programs\ATHRIX"
set "SRC=%~dp0app"
echo Installing ATHRIX to %DEST% ...
if not exist "%DEST%" mkdir "%DEST%"
xcopy /E /I /Y "%SRC%" "%DEST%\app" >nul
copy /Y "%~dp0athrix.ico" "%DEST%\athrix.ico" >nul
if not exist "%DEST%\python\python.exe" (
  echo Downloading Python runtime ^(one time, about 15 MB^)...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-embed-amd64.zip' -OutFile '%TEMP%\athrix-python.zip'; Expand-Archive -Force '%TEMP%\athrix-python.zip' '%DEST%\python'"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-Content '%DEST%\python\python312._pth') -replace '#import site','import site' | Set-Content '%DEST%\python\python312._pth'; Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%TEMP%\athrix-get-pip.py'"
  "%DEST%\python\python.exe" "%TEMP%\athrix-get-pip.py" -q
)
echo Installing ATHRIX components ^(one time^)...
"%DEST%\python\python.exe" -m pip install -q -r "%DEST%\app\requirements.txt"
> "%DEST%\ATHRIX.bat" echo @echo off
>>"%DEST%\ATHRIX.bat" echo title ATHRIX
>>"%DEST%\ATHRIX.bat" echo "%DEST%\python\python.exe" "%DEST%\app\desktop\athrix_desktop.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\ATHRIX.lnk'); $s.TargetPath='%DEST%\ATHRIX.bat'; $s.IconLocation='%DEST%\athrix.ico'; $s.WorkingDirectory='%DEST%'; $s.Save()"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Remove-Item -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Desktop')+'\PROJECT-K.lnk')"
echo.
echo Done. Double-click the ATHRIX shortcut on your Desktop.
echo Your data and API-key settings: %%LOCALAPPDATA%%\ATHRIX
pause
