# Y2W Dev Environment Restart
# Usage: .\restart-dev.ps1
# Cleans dev ports only (8001, 3001) - leaves production (3000) untouched.

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$DevBackendPort = 8001
$DevFrontendPort = 3001
# Only clean dev ports, never touch production (3000)
$DevPorts = @(8001, 3001)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Dev Environment Restart" -ForegroundColor Cyan
Write-Host "  Production (port 3000) will NOT be affected" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. Kill all dev processes and wait for ports to be truly free ---
Write-Host "[1/4] Cleaning dev ports ($($DevPorts -join ', '))..." -ForegroundColor Yellow

# Step 1a: Kill all processes holding dev ports (by port ownership)
foreach ($port in $DevPorts) {
    $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $procId = $c.OwningProcess
        if ($procId -eq 0) { continue }
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            cmd /c "taskkill /F /T /PID $procId >nul 2>&1"
            Write-Host "  Killed PID $procId ($($proc.ProcessName)) port $port" -ForegroundColor Green
        }
    }
}

# Step 1b: Also kill orphaned uvicorn children that are still on dev ports
$killedPids = @{}
$devPortPids = @{}
foreach ($port in $DevPorts) {
    $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    foreach ($c in $conns) { $devPortPids[$c.OwningProcess] = $true }
}
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='python3.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
    $cmdLine = $_.CommandLine
    if ($cmdLine -and $cmdLine -match 'uvicorn') {
        if (-not $killedPids.ContainsKey($_.ProcessId) -and $devPortPids.ContainsKey($_.ProcessId)) {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            $null = cmd /c "taskkill /F /T /PID $($_.ProcessId) 2>&1"
            Write-Host "  Killed PID $($_.ProcessId) (dev backend)" -ForegroundColor Green
            $killedPids[$_.ProcessId] = $true
        }
    }
}
# Wait for all killed processes to actually exit
Start-Sleep -Seconds 3

# Step 1c: Wait for ports to be truly free
function Wait-PortFree($port, $maxRetries = 30, $waitMs = 500) {
    for ($attempt = 1; $attempt -le $maxRetries; $attempt++) {
        $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
        if (-not $conns) { return $true }
        # Check if remaining sockets are from live processes — kill them too
        foreach ($c in $conns) {
            $procId = $c.OwningProcess
            if ($procId -eq 0) { continue }
            $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
            if ($proc) {
                cmd /c "taskkill /F /T /PID $procId >nul 2>&1"
                Write-Host "  Killed stray PID $procId on attempt $attempt" -ForegroundColor Green
            }
        }
        Start-Sleep -Milliseconds $waitMs
    }
    Write-Host "  WARNING: Port ${port} may still have ghost sockets" -ForegroundColor Yellow
    return $true
}

foreach ($port in $DevPorts) {
    Wait-PortFree $port | Out-Null
}

# --- 2. Start dev backend ---
Write-Host "[2/4] Starting dev backend (port $DevBackendPort)..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $DevBackendPort

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $DevBackendPort `
    -WorkingDirectory $BackendDir `
    -WindowStyle Hidden

Start-Sleep -Seconds 3

try {
    $r = Invoke-WebRequest -Uri "http://localhost:$DevBackendPort/api/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
    if ($r.StatusCode -eq 200) {
        Write-Host "  Dev backend ready: http://localhost:$DevBackendPort" -ForegroundColor Green
    }
} catch {
    Write-Host "  Backend may have failed to start." -ForegroundColor Red
    Write-Host "  Log: D:/d-work/data/logs/y2w/app_$DevBackendPort.log" -ForegroundColor White
}

# --- 3. Start dev frontend ---
Write-Host "[3/4] Starting dev frontend (port $DevFrontendPort, API -> $DevBackendPort)..." -ForegroundColor Yellow

$env:VITE_API_PORT = $DevBackendPort
$env:VITE_DEV_PORT = $DevFrontendPort

Start-Process -FilePath "cmd" `
    -ArgumentList "/c", "set VITE_API_PORT=$DevBackendPort && set VITE_DEV_PORT=$DevFrontendPort && npm run dev" `
    -WorkingDirectory $FrontendDir `
    -WindowStyle Hidden

Start-Sleep -Seconds 5

try {
    $r = Invoke-WebRequest -Uri "http://localhost:$DevFrontendPort" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
    if ($r.StatusCode -eq 200) {
        Write-Host "  Dev frontend ready: http://localhost:$DevFrontendPort" -ForegroundColor Green
    }
} catch {
    Write-Host "  Frontend may still be starting (Vite cold start is slow), retry in a moment." -ForegroundColor Yellow
}

# --- 4. Summary ---
Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Dev environment ready!" -ForegroundColor Green
Write-Host "  Frontend : http://localhost:$DevFrontendPort" -ForegroundColor White
Write-Host "  Backend  : http://localhost:$DevBackendPort" -ForegroundColor White
Write-Host "  Backend log : D:/d-work/data/logs/y2w/app_$DevBackendPort.log" -ForegroundColor White
Write-Host "  Production (port 3000) was NOT touched" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
