# Pre-upgrade backup for ATHRIX 2.0.0: database (+WAL/SHM), settings.env
# (API keys - treat the backup folder as secret), legacy PROJECT-K data,
# any app\.env, and the previous version stamp. Writes rollback notes.
param(
  [Parameter(Mandatory=$true)][string]$Dest,
  [Parameter(Mandatory=$true)][string]$DataDirs,
  [Parameter(Mandatory=$true)][string]$BackupDir
)
$ErrorActionPreference = "Stop"
$Version = "2.0.0"
try {
  New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
  $dirs = $DataDirs -split ";" | Where-Object { $_ }
  $copied = @()
  $index = 0
  foreach ($d in $dirs) {
    $index++
    if (-not (Test-Path $d)) { continue }
    $prefix = if ($index -eq 1) { "" } else { "legacy-" }
    foreach ($name in @("athrix.db","athrix.db-wal","athrix.db-shm",
                        "project-k.db","project-k.db-wal","project-k.db-shm",
                        "settings.env")) {
      $src = Join-Path $d $name
      if (Test-Path $src) {
        Copy-Item $src (Join-Path $BackupDir ($prefix + $name)) -Force
        $copied += ($prefix + $name)
      }
    }
  }
  $appEnv = Join-Path $Dest "app\.env"
  if (Test-Path $appEnv) {
    Copy-Item $appEnv (Join-Path $BackupDir "app.env.bak") -Force
    $copied += "app.env.bak"
  }
  $stamp = Join-Path $Dest "version.txt"
  if (Test-Path $stamp) {
    Copy-Item $stamp (Join-Path $BackupDir "previous-version.txt") -Force
    $copied += "previous-version.txt"
  }
  $note = @"
ATHRIX $Version pre-upgrade backup
Created: $(Get-Date -Format o)
Files: $($copied -join ', ')
WARNING: settings.env in this folder may contain API keys. Never share it.

Rollback: run Rollback-ATHRIX.bat from the installer folder (or
%LOCALAPPDATA%\Programs\ATHRIX\app\desktop\Rollback-ATHRIX.bat).
It stops ATHRIX, swaps the previous app folder back, and restores the
database/settings from the newest pre-upgrade backup. Pass a backup
folder path as its first argument to choose a specific backup.
Note: an older app refuses a newer-schema database by design, which is
why the database above is restored together with the old app.
"@
  Set-Content -Path (Join-Path $BackupDir "BACKUP-README.txt") -Value $note -Encoding ASCII
  if ($copied.Count -eq 0) { Write-Host "No existing ATHRIX data found; nothing to back up (fresh install)." }
  else { Write-Host "Backed up $($copied.Count) file(s) to $BackupDir" }
  exit 0
} catch {
  Write-Error "Backup failed: $($_.Exception.Message)"
  exit 1
}
