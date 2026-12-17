@echo off
setlocal
title PROJECT-K installer
set "DEST=%LOCALAPPDATA%\Programs\PROJECT-K"
set "SRC=%~dp0app"
echo Installing PROJECT-K to %DEST% ...
if not exist "%DEST%" mkdir "%DEST%"
xcopy /E /I /Y "%SRC%" "%DEST%\app" >nul
copy /Y "%~dp0project-k.ico" "%DEST%\project-k.ico" >nul
if not exist "%DEST%\python\python.exe" (
  echo Downloading Python runtime ^(one time, about 15 MB^)...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-embed-amd64.zip' -OutFile '%TEMP%\pk-python.zip'; Expand-Archive -Force '%TEMP%\pk-python.zip' '%DEST%\python'"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-Content '%DEST%\python\python312._pth') -replace '#import site','import site' | Set-Content '%DEST%\python\python312._pth'; Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%TEMP%\pk-get-pip.py'"
  "%DEST%\python\python.exe" "%TEMP%\pk-get-pip.py" -q
)
echo Installing PROJECT-K components ^(one time^)...
"%DEST%\python\python.exe" -m pip install -q -r "%DEST%\app\requirements.txt"
> "%DEST%\PROJECT-K.bat" echo @echo off
>>"%DEST%\PROJECT-K.bat" echo title PROJECT-K
>>"%DEST%\PROJECT-K.bat" echo "%DEST%\python\python.exe" "%DEST%\app\desktop\project_k_desktop.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\PROJECT-K.lnk'); $s.TargetPath='%DEST%\PROJECT-K.bat'; $s.IconLocation='%DEST%\project-k.ico'; $s.WorkingDirectory='%DEST%'; $s.Save()"
echo.
echo Done. Double-click the PROJECT-K shortcut on your Desktop.
echo Your data and API-key settings: %%LOCALAPPDATA%%\PROJECT-K
pause
