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

# --- 1. Clean dev ports only (verify port is actually freed before starting) ---
Write-Host "[1/4] Cleaning dev ports ($($DevPorts -join ', '))..." -ForegroundColor Yellow

function Free-Port($port, $alsoKillProcessName, $maxRetries = 15, $waitMs = 1000) {
    for ($attempt = 1; $attempt -le $maxRetries; $attempt++) {
        $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
        if (-not $conns) { return $true }
        $procIds = $conns.OwningProcess | Sort-Object -Unique
        $anyKilled = $false
        $allGhost = $true
        foreach ($procId in $procIds) {
            if ($procId -eq 0) { continue }
            $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
            if ($proc) {
                $allGhost = $false
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                Write-Host "  Stopped PID $procId ($($proc.ProcessName)) port $port" -ForegroundColor Green
                $anyKilled = $true
            } else {
                Write-Host "  Ghost socket PID $procId on port $port, waiting for OS cleanup..." -ForegroundColor Gray
            }
        }
        # If all entries on this port are ghost sockets, aggressively kill
        # all processes of the given name to release stale SO_REUSEADDR handles.
        # Exclude processes that hold the production port (3000) to avoid accidental kill.
        if ($allGhost -and $alsoKillProcessName) {
            $prodProcIds = @()
            $prodConns = Get-NetTCPConnection -LocalPort 3000 -ErrorAction SilentlyContinue
            if ($prodConns) { $prodProcIds = $prodConns.OwningProcess | Sort-Object -Unique }
            $related = Get-Process -Name $alsoKillProcessName -ErrorAction SilentlyContinue
            if ($related) {
                foreach ($r in $related) {
                    if ($r.Id -in $prodProcIds) {
                        Write-Host "  Skipping PID $($r.Id) ($alsoKillProcessName) - holds production port 3000" -ForegroundColor DarkGray
                        continue
                    }
                    Write-Host "  Clearing $alsoKillProcessName PID $($r.Id) to release stale socket on port $port" -ForegroundColor Yellow
                    Stop-Process -Id $r.Id -Force -ErrorAction SilentlyContinue
                    $anyKilled = $true
                }
            }
        }
        Start-Sleep -Milliseconds $waitMs
        $check = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
        if (-not $check) {
            if ($attempt -gt 1) { Write-Host "  Port $port freed on attempt $attempt" -ForegroundColor Green }
            return $true
        }
        if ($attempt -gt 1 -and $anyKilled) {
            Write-Host "  Port $port still occupied, retry $attempt/$maxRetries..." -ForegroundColor Yellow
        }
    }
    Write-Host "  ERROR: Failed to free port $port after $maxRetries attempts!" -ForegroundColor Red
    $leftover = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    if ($leftover) {
        $leftover | ForEach-Object { Write-Host "  Still bound: PID $($_.OwningProcess)" -ForegroundColor Red }
    }
    return $false
}

# Port -> process name mapping for aggressive ghost-socket cleanup
$portProcessMap = @{ 8001 = "python"; 3001 = "node" }

$allFreed = $true
foreach ($port in $DevPorts) {
    $procName = $portProcessMap[$port]
    $freed = Free-Port $port $procName
    if (-not $freed) { $allFreed = $false }
}
if (-not $allFreed) {
    Write-Host "  One or more dev ports could not be freed. Aborting." -ForegroundColor Red
    exit 1
}

# --- 2. Start dev backend ---
Write-Host "[2/4] Starting dev backend (port $DevBackendPort, --reload)..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $DevBackendPort

Start-Process -FilePath "python" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $DevBackendPort, "--reload" `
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
