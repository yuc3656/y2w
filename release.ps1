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
$SearchWslDistro = if ($env:Y2W_SEARCH_WSL_DISTRO) { $env:Y2W_SEARCH_WSL_DISTRO } else { "Ubuntu-24.04" }
$SearchUrl = if ($env:Y2W_SEARCH_URL) { $env:Y2W_SEARCH_URL.TrimEnd('/') } else { "http://127.0.0.1:7700" }

# --- Helper: Check admin privileges ---
function Test-AdminPrivileges {
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- Helper: Kill process with error detection ---
function Stop-ProcessSafely($procId, $description) {
    $result = cmd /c "taskkill /F /T /PID $procId 2>&1"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [WARNING] Failed to kill PID $procId ($description)" -ForegroundColor Red
        Write-Host "    Error: $result" -ForegroundColor Gray
        return $false
    }
    Write-Host "  Stopped PID $procId ($description)" -ForegroundColor Green
    return $true
}

# --- Helper: Wait for port to be free ---
function Wait-PortFree($port, $maxRetries = 10) {
    for ($i = 1; $i -le $maxRetries; $i++) {
        $live = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -ne 0 -and $_.State -ne 'TimeWait' }
        if (-not $live) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$PackageDir = Join-Path $PackagesDir $Timestamp

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Release: $Timestamp" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. Build frontend ---
Write-Host "[1/5] Building frontend..." -ForegroundColor Yellow
Push-Location $FrontendDir
# 通过 cmd 运行：npm/vite 的 stderr 警告会被 cmd 合并进输出，
# 避免 PowerShell 7 把原生 stderr 警告当成 NativeCommandError 中断脚本
cmd /c "npm run build 2>&1"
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

# Ensure the WSL-hosted full-text search service is available before backend startup.
try {
    wsl.exe -d $SearchWslDistro -u root -- systemctl start meilisearch
    $searchHealth = Invoke-WebRequest -Uri "$SearchUrl/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
    if ($searchHealth.StatusCode -eq 200) {
        Write-Host "  Meilisearch ready: $SearchUrl" -ForegroundColor Green
    }
} catch {
    Write-Host "  [WARNING] Meilisearch unavailable; document search will be disabled." -ForegroundColor Yellow
}

# Check admin privileges
if (-not (Test-AdminPrivileges)) {
    Write-Host "  [WARNING] Not running as Administrator - process kill may fail!" -ForegroundColor Red
    Write-Host "  Tip: Right-click VSCode -> Run as Administrator" -ForegroundColor Yellow
}

# Stop old production
$conns = Get-NetTCPConnection -LocalPort $ProdPort -ErrorAction SilentlyContinue
foreach ($c in $conns) {
    $procId = $c.OwningProcess
    if ($procId -eq 0) { continue }
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc) {
        Stop-ProcessSafely $procId $proc.ProcessName | Out-Null
    }
}
# Also kill orphaned uvicorn children that are still on the production port
$prodPortPids = @{}
$conns2 = Get-NetTCPConnection -LocalPort $ProdPort -ErrorAction SilentlyContinue
foreach ($c in $conns2) { $prodPortPids[$c.OwningProcess] = $true }
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='python3.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
    $cmdLine = $_.CommandLine
    if ($cmdLine -and $cmdLine -match 'uvicorn' -and $prodPortPids.ContainsKey($_.ProcessId)) {
        Stop-ProcessSafely $_.ProcessId "orphaned uvicorn" | Out-Null
    }
}

# Verify port is actually free
if (-not (Wait-PortFree $ProdPort)) {
    Write-Host ""
    Write-Host "  [ERROR] Port $ProdPort is still in use after kill attempts!" -ForegroundColor Red
    Write-Host "  Possible causes:" -ForegroundColor Yellow
    Write-Host "    1. Not running as Administrator (most common)" -ForegroundColor Yellow
    Write-Host "    2. Process is protected or locked" -ForegroundColor Yellow
    Write-Host "  Solution: Run this script from an Administrator PowerShell" -ForegroundColor Yellow
    Write-Host ""
    exit 1
}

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
