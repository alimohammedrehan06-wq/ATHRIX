# Build ATHRIX 2.0.0 .exe + installer on Windows. Run from repo root:
#   powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
# Every native command is exit-code checked; SHA256SUMS.txt covers release\.
$ErrorActionPreference = "Stop"
$Version = "2.0.0"
function Invoke-Checked([string]$What, [scriptblock]$Cmd) {
  & $Cmd
  if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" }
}
try {
  Invoke-Checked "pip upgrade" { python -m pip install --upgrade pip }
  Invoke-Checked "dependency install" { python -m pip install -r requirements.txt pyinstaller==6.11.1 }
  Invoke-Checked "PyInstaller build" { python -m PyInstaller --noconfirm --clean --distpath dist-desktop desktop\ATHRIX.spec }
  if (-not (Test-Path "dist-desktop\ATHRIX\ATHRIX.exe")) { throw "ATHRIX.exe was not produced" }
  New-Item -ItemType Directory -Force release | Out-Null
  Set-Content -Path "release\version.txt" -Value $Version -Encoding ASCII
  Compress-Archive -Path dist-desktop\ATHRIX -DestinationPath release\ATHRIX-portable.zip -Force
  $iscc = Get-Command iscc -ErrorAction SilentlyContinue
  if ($iscc) { Invoke-Checked "Inno Setup installer" { & $iscc.Source desktop\installer.iss } }
  else { Write-Warning "Inno Setup (iscc) not found: portable zip built, installer skipped." }
  & powershell -NoProfile -ExecutionPolicy Bypass -File desktop\Write-Sha256Sums.ps1 -Root release -OutFile release\SHA256SUMS.txt
  if ($LASTEXITCODE -ne 0) { throw "SHA256SUMS generation failed" }
  Write-Host "Done. ATHRIX $Version in release\ and dist-desktop\ATHRIX\ATHRIX.exe"
} catch {
  Write-Error "ATHRIX $Version build failed: $($_.Exception.Message)"
  exit 1
}
