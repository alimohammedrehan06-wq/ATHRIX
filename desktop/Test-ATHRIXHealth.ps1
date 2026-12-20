# Wait until the ATHRIX 2.0.0 desktop instance answers /api/health.
param(
  [Parameter(Mandatory=$true)][string]$DataDirs,
  [int]$TimeoutSeconds = 30
)
$ErrorActionPreference = "Stop"
$dirs = $DataDirs -split ";" | Where-Object { $_ }
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
  foreach ($d in $dirs) {
    $lock = Join-Path $d "instance.json"
    if (Test-Path $lock) {
      try {
        $port = [int]((Get-Content $lock -Raw | ConvertFrom-Json).port)
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 2 -UseBasicParsing
        if ($r.StatusCode -eq 200) {
          Write-Host "ATHRIX 2.0.0 is running: http://127.0.0.1:$port/"
          exit 0
        }
      } catch {}
    }
  }
  Start-Sleep -Seconds 1
}
Write-Error "ATHRIX 2.0.0 did not answer /api/health within $TimeoutSeconds s. Check the ATHRIX console window for the error."
exit 1
