# Write SHA256SUMS.txt (sha256sum format) for every file under -Root,
# excluding caches and the sums file itself. Used by the 2.0.0 installer
# so an installed tree can be verified later, and for release folders.
param(
  [Parameter(Mandatory=$true)][string]$Root,
  [Parameter(Mandatory=$true)][string]$OutFile
)
$ErrorActionPreference = "Stop"
try {
  $rootFull = (Resolve-Path $Root).Path
  $outFull = [IO.Path]::GetFullPath($OutFile)
  $lines = Get-ChildItem -Path $rootFull -Recurse -File |
    Where-Object {
      $_.FullName -ne $outFull -and
      $_.FullName -notmatch "__pycache__" -and $_.Extension -ne ".pyc"
    } | Sort-Object FullName | ForEach-Object {
      $rel = $_.FullName.Substring($rootFull.Length).TrimStart("\","/") -replace "\\","/"
      $hash = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLower()
      "$hash  $rel"
    }
  if (-not $lines) { throw "No files found under $Root" }
  Set-Content -Path $outFull -Value $lines -Encoding ASCII
  Write-Host "Wrote $($lines.Count) SHA256 sums to $outFull"
  exit 0
} catch {
  Write-Error "Write-Sha256Sums failed: $($_.Exception.Message)"
  exit 1
}
