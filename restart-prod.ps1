# Y2W Production Restart
# Usage: .\restart-prod.ps1
# Restarts production from the latest frozen release package.
# Does NOT rebuild frontend or touch source code.
# Run release.ps1 first if you need to pick up code changes.

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$ReleaseDir = Join-Path $ProjectRoot "release"
$CurrentFile = Join-Path $ReleaseDir "current.txt"
$ProdPort = 3000

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Production Restart" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. Find active release ---
if (-not (Test-Path $CurrentFile)) {
    Write-Host "  ERROR: No release found!" -ForegroundColor Red
    Write-Host "  Run .\release.ps1 first to create a release." -ForegroundColor Yellow
    exit 1
}

$ReleaseVersion = (Get-Content $CurrentFile).Trim()
$PackageDir = Join-Path (Join-Path $ReleaseDir "packages") $ReleaseVersion
$PkgBackendDir = Join-Path $PackageDir "backend"

if (-not (Test-Path $PkgBackendDir)) {
    Write-Host "  ERROR: Release package not found: $PackageDir" -ForegroundColor Red
    Write-Host "  Run .\release.ps1 to create a new release." -ForegroundColor Yellow
    exit 1
}

Write-Host "  Active release: $ReleaseVersion" -ForegroundColor Green
Write-Host "  Package: $PackageDir" -ForegroundColor Gray

# --- 2. Stop production (verify port is actually freed before starting) ---
Write-Host "[1/3] Stopping production (port $ProdPort)..." -ForegroundColor Yellow

function Free-Port($port, $maxRetries = 15, $waitMs = 1000) {
    for ($attempt = 1; $attempt -le $maxRetries; $attempt++) {
        $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
        if (-not $conns) { return $true }
        $procIds = $conns.OwningProcess | Sort-Object -Unique
        $anyKilled = $false
        foreach ($procId in $procIds) {
            if ($procId -eq 0) { continue }
            $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
            if ($proc) {
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                Write-Host "  Stopped PID $procId ($($proc.ProcessName))" -ForegroundColor Green
                $anyKilled = $true
            } else {
                cmd /c "taskkill /F /PID $procId >nul 2>&1"
                Write-Host "  Ghost socket PID $procId on port $port, waiting for OS cleanup (attempt $attempt/$maxRetries)..." -ForegroundColor Gray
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

$freed = Free-Port $ProdPort
if (-not $freed) {
    Write-Host "  Port $ProdPort could not be freed. Aborting." -ForegroundColor Red
    exit 1
}

# --- 3. Start from frozen package ---
Write-Host "[2/3] Starting from release $ReleaseVersion..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $ProdPort

Start-Process -FilePath "python" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $ProdPort `
    -WorkingDirectory $PkgBackendDir `
    -WindowStyle Hidden

Start-Sleep -Seconds 3

# --- Health check ---
Write-Host "[3/3] Health check..." -ForegroundColor Yellow

$healthy = $false
for ($i = 1; $i -le 5; $i++) {
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:$ProdPort/api/health" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
        if ($response.StatusCode -eq 200) {
            $healthy = $true
            break
        }
    } catch {
        Write-Host "  Waiting... ($i/5)" -ForegroundColor Gray
        Start-Sleep -Seconds 2
    }
}

if (-not $healthy) {
    Write-Host "  Health check failed!" -ForegroundColor Red
    Write-Host "  Log: D:/d-work/data/logs/y2w/app_$ProdPort.log" -ForegroundColor White
    exit 1
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Production ready!" -ForegroundColor Green
Write-Host "  Release : $ReleaseVersion" -ForegroundColor White
Write-Host "  URL     : http://localhost:$ProdPort" -ForegroundColor White
Write-Host "  Package : $PackageDir" -ForegroundColor Gray
Write-Host "========================================" -ForegroundColor Cyan
