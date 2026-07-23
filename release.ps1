# Y2W Release - Create a frozen release package
# Usage: .\release.ps1
# Builds frontend, freezes backend+frontend into a timestamped package,
# then restarts production from the new package.

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$ReleaseDir = Join-Path $ProjectRoot "release"
$PackagesDir = Join-Path $ReleaseDir "packages"
$CurrentFile = Join-Path $ReleaseDir "current.txt"
$ProdPort = 3000

$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$PackageDir = Join-Path $PackagesDir $Timestamp

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Release: $Timestamp" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. Build frontend ---
Write-Host "[1/5] Building frontend..." -ForegroundColor Yellow
Push-Location $FrontendDir
npm run build
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Frontend build failed!" -ForegroundColor Red
    Pop-Location
    exit 1
}
Pop-Location
Write-Host "  Build complete" -ForegroundColor Green

# --- 2. Create package directory ---
Write-Host "[2/5] Creating package $Timestamp..." -ForegroundColor Yellow
New-Item -ItemType Directory -Path (Join-Path $PackageDir "frontend\dist") -Force | Out-Null

# --- 3. Freeze backend ---
Write-Host "[3/5] Freezing backend..." -ForegroundColor Yellow

# Copy backend source (exclude venv, __pycache__, pyc files)
$excludeDirs = @(".venv", "__pycache__", ".git", "release")
$backendTarget = Join-Path $PackageDir "backend"
New-Item -ItemType Directory -Path $backendTarget -Force | Out-Null

Get-ChildItem -Path $BackendDir -Exclude $excludeDirs | ForEach-Object {
    Copy-Item -Path $_.FullName -Destination (Join-Path $backendTarget $_.Name) -Recurse -Force
}
# Clean up any __pycache__ that got copied inside subdirectories
Get-ChildItem -Path $backendTarget -Directory -Recurse -Filter "__pycache__" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

Write-Host "  Backend frozen to $backendTarget" -ForegroundColor Green

# --- 4. Freeze frontend dist ---
Write-Host "[4/5] Freezing frontend dist..." -ForegroundColor Yellow

$frontendDistTarget = Join-Path $PackageDir "frontend\dist"
Copy-Item -Path (Join-Path $FrontendDir "dist\*") -Destination $frontendDistTarget -Recurse -Force

Write-Host "  Frontend dist frozen" -ForegroundColor Green

# --- 5. Update current pointer ---
Write-Host "[5/5] Updating current -> $Timestamp..." -ForegroundColor Yellow
$Timestamp | Out-File -FilePath $CurrentFile -Encoding ascii -NoNewline
Write-Host "  Current set to $Timestamp" -ForegroundColor Green

# --- Restart production from new package ---
Write-Host ""
Write-Host "Restarting production from new package..." -ForegroundColor Yellow

# Stop old production (verify port is actually freed before starting)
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

# Start from frozen package
$env:Y2W_SERVER_PORT = $ProdPort
$pkgBackendDir = Join-Path $PackageDir "backend"

Start-Process -FilePath "python" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $ProdPort `
    -WorkingDirectory $pkgBackendDir `
    -WindowStyle Hidden

Start-Sleep -Seconds 3

# Health check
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

Write-Host ""
if ($healthy) {
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host "  Release $Timestamp deployed!" -ForegroundColor Green
    Write-Host "  URL: http://localhost:$ProdPort" -ForegroundColor White
    Write-Host "  Package: $PackageDir" -ForegroundColor White
    Write-Host "========================================" -ForegroundColor Cyan
} else {
    Write-Host "  Health check failed!" -ForegroundColor Red
    Write-Host "  Log: D:/d-work/data/logs/y2w/app_$ProdPort.log" -ForegroundColor White
    exit 1
}
