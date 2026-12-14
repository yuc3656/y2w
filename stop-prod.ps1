# Y2W Production Stop
# Usage: .\stop-prod.ps1
# Stops production backend (3000), dev environment untouched.

$ErrorActionPreference = 'Stop'
if (Get-Service -Name Y2WApp -ErrorAction SilentlyContinue) {
    $version = (Get-Content "$PSScriptRoot\release\current.txt" -Raw).Trim()
    & "$PSScriptRoot\native-services.ps1" -CheckOnly -RequireIdle -Backend "$PSScriptRoot\release\packages\$version\backend"
    Stop-Service -Name Y2WApp -ErrorAction Stop
    Write-Host "Y2WApp stopped. Database and proxy services were left running."
    return
}
$ProdPort = 3000

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Production Stop" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

$killed = 0
$conns = Get-NetTCPConnection -LocalPort $ProdPort -ErrorAction SilentlyContinue
foreach ($c in $conns) {
    $procId = $c.OwningProcess
    if ($procId -eq 0) { continue }
    cmd /c "taskkill /F /T /PID $procId >nul 2>&1"
    Write-Host "  Killed PID $procId (port $ProdPort)" -ForegroundColor Green
    $killed++
}

if ($killed -eq 0) {
    Write-Host "  Production not running." -ForegroundColor DarkGray
} else {
    Write-Host "`n  Production stopped." -ForegroundColor Green
}
