# Build PROJECT-K.exe + installer on Windows. Run from repo root:
#   powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller==6.11.1
python -m PyInstaller --noconfirm --clean --distpath dist-desktop desktop\PROJECT-K.spec
New-Item -ItemType Directory -Force release | Out-Null
Compress-Archive -Path dist-desktop\PROJECT-K -DestinationPath release\PROJECT-K-portable.zip -Force
$iscc = Get-Command iscc -ErrorAction SilentlyContinue
if ($iscc) { & $iscc.Source desktop\installer.iss }
else { Write-Warning "Inno Setup (iscc) not found: portable zip built, installer skipped." }
Write-Host "Done. See release\ and dist-desktop\PROJECT-K\PROJECT-K.exe"
