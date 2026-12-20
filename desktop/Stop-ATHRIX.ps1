# Stop a running ATHRIX 2.0.0 desktop instance gracefully.
# Safety rules (audit fix): match ONLY the exact installed executable paths
# below, never a broad command-line substring; always exclude this script's
# own PID ($PID), so the stopper/installer can never kill itself or an
# editor/terminal that merely mentions ATHRIX. The instance lock is deleted
# only AFTER the process is verified exited; if it will not exit, this
# script fails and leaves the lock untouched.
param(
  [Parameter(Mandatory=$true)][string]$Dest,
  [Parameter(Mandatory=$true)][string]$DataDirs,
  [int]$TimeoutSeconds = 15,
  [switch]$ForceAfterTimeout
)
$ErrorActionPreference = "Stop"
$Version = "2.0.0"
$exactPython = Join-Path $Dest "python\python.exe"
$exactExe    = Join-Path $Dest "ATHRIX.exe"
$exactScript = Join-Path $Dest "app\desktop\athrix_desktop.py"
$dirs = $DataDirs -split ";" | Where-Object { $_ }

function Get-AthrixProcesses {
  Get-CimInstance Win32_Process | Where-Object {
    $_.ProcessId -ne $PID -and $_.ExecutablePath -and
    (($_.ExecutablePath -eq $exactExe) -or
     ($_.ExecutablePath -eq $exactPython -and $_.CommandLine -and
      $_.CommandLine.IndexOf($exactScript, [StringComparison]::OrdinalIgnoreCase) -ge 0))
  }
}
function Test-Alive([int]$Id) {
  return [bool](Get-Process -Id $Id -ErrorAction SilentlyContinue)
}
function Wait-Exit([int[]]$Ids, [int]$Seconds) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  while ((Get-Date) -lt $deadline) {
    if (-not ($Ids | Where-Object { Test-Alive $_ })) { return $true }
    Start-Sleep -Milliseconds 500
  }
  return (-not ($Ids | Where-Object { Test-Alive $_ }))
}

try {
  $procs = @(Get-AthrixProcesses)
  $stoppedIds = @()
  if ($procs.Count -gt 0) {
    $ids = @($procs | ForEach-Object { [int]$_.ProcessId })
    Write-Host "Asking ATHRIX $Version (PID $($ids -join ', ')) to shut down gracefully..."
    # Graceful request: the 2.0.0 launcher watches for shutdown.request in
    # its data folder and stops uvicorn cleanly (DB checkpointed, lock
    # removed by the app itself). Older launchers ignore it; see fallback.
    foreach ($d in $dirs) {
      if (Test-Path $d) {
        Set-Content -Path (Join-Path $d "shutdown.request") -Value $Version -Encoding ASCII
      }
    }
    foreach ($p in $procs) {
      # Also try a window close for the packaged .exe (no-op if no window).
      try { (Get-Process -Id $p.ProcessId).CloseMainWindow() | Out-Null } catch {}
    }
    if (-not (Wait-Exit $ids $TimeoutSeconds)) {
      if (-not $ForceAfterTimeout) {
        Write-Error "ATHRIX did not exit within $TimeoutSeconds s. Lock left untouched; close the ATHRIX console window manually and retry."
        exit 1
      }
      Write-Warning "ATHRIX did not exit gracefully; force-stopping the exact matched PID(s) only."
      foreach ($id in $ids) {
        if ($id -ne $PID -and (Test-Alive $id)) {
          $live = Get-Process -Id $id -ErrorAction SilentlyContinue
          if ($live -and ($live.Path -eq $exactPython -or $live.Path -eq $exactExe)) {
            Stop-Process -Id $id -Force -ErrorAction Stop
          }
        }
      }
      if (-not (Wait-Exit $ids 10)) {
        Write-Error "ATHRIX process still running after force-stop. Lock left untouched; aborting."
        exit 1
      }
    }
    $stoppedIds = $ids
    Write-Host "ATHRIX verified exited."
  } else {
    Write-Host "No running ATHRIX $Version instance found at $Dest."
  }

  # Only now, with exit verified (or no exact process running), may locks go.
  foreach ($d in $dirs) {
    $lock = Join-Path $d "instance.json"
    $flag = Join-Path $d "shutdown.request"
    if (Test-Path $flag) { Remove-Item $flag -Force -ErrorAction SilentlyContinue }
    if (Test-Path $lock) {
      $lockPid = $null
      try { $lockPid = [int]((Get-Content $lock -Raw | ConvertFrom-Json).pid) } catch {}
      if ($lockPid -and (Test-Alive $lockPid) -and ($stoppedIds -notcontains $lockPid)) {
        Write-Warning "Lock $lock names live PID $lockPid (not the installed ATHRIX); leaving it untouched."
      } else {
        Remove-Item $lock -Force
        Write-Host "Removed stale instance lock: $lock"
      }
    }
  }
  exit 0
} catch {
  Write-Error "Stop-ATHRIX failed: $($_.Exception.Message)"
  exit 1
}
