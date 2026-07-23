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

# Stop old production
$conns = Get-NetTCPConnection -LocalPort $ProdPort -ErrorAction SilentlyContinue
foreach ($c in $conns) {
    $procId = $c.OwningProcess
    if ($procId -eq 0) { continue }
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc) {
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        $null = cmd /c "taskkill /F /T /PID $procId 2>&1"
        Write-Host "  Stopped PID $procId ($($proc.ProcessName))" -ForegroundColor Green
    }
}
# Also kill orphaned uvicorn children that are still on the production port
$prodPortPids = @{}
$conns2 = Get-NetTCPConnection -LocalPort $ProdPort -ErrorAction SilentlyContinue
foreach ($c in $conns2) { $prodPortPids[$c.OwningProcess] = $true }
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='python3.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
    $cmdLine = $_.CommandLine
    if ($cmdLine -and $cmdLine -match 'uvicorn' -and $prodPortPids.ContainsKey($_.ProcessId)) {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        $null = cmd /c "taskkill /F /T /PID $($_.ProcessId) 2>&1"
        Write-Host "  Stopped PID $($_.ProcessId) (orphaned uvicorn)" -ForegroundColor Green
    }
}
Start-Sleep -Seconds 3

# Start from frozen package
$env:Y2W_SERVER_PORT = $ProdPort
$pkgBackendDir = Join-Path $PackageDir "backend"

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
Start-Process -FilePath $VenvPython `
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
