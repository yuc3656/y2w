# Y2W Dev Environment Stop
# Usage: .\stop-dev.ps1
# Stops dev backend (8001) + frontend (3001), production (3000) untouched.

$DevPorts = @(8001, 3001)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Dev Environment Stop" -ForegroundColor Cyan
Write-Host "  Production (port 3000) will NOT be affected" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

$killed = 0
foreach ($port in $DevPorts) {
    $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $procId = $c.OwningProcess
        if ($procId -eq 0) { continue }
        cmd /c "taskkill /F /T /PID $procId >nul 2>&1"
        Write-Host "  Killed PID $procId (port $port)" -ForegroundColor Green
        $killed++
    }
}

if ($killed -eq 0) {
    Write-Host "  No dev services running." -ForegroundColor DarkGray
} else {
    Write-Host "`n  Dev environment stopped." -ForegroundColor Green
}
