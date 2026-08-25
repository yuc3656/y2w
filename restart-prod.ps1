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

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W Production Restart" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- Ensure Meilisearch in WSL is running ---
Write-Host "[0/3] Ensuring Meilisearch is running..." -ForegroundColor Yellow
try {
    wsl.exe -d $SearchWslDistro -u root -- systemctl start meilisearch
    $searchHealth = Invoke-WebRequest -Uri "$SearchUrl/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
    if ($searchHealth.StatusCode -eq 200) {
        Write-Host "  Meilisearch ready: $SearchUrl" -ForegroundColor Green
    }
} catch {
    Write-Host "  [WARNING] Meilisearch unavailable; document search will be disabled." -ForegroundColor Yellow
}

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

# Check admin privileges
if (-not (Test-AdminPrivileges)) {
    Write-Host "  [WARNING] Not running as Administrator - process kill may fail!" -ForegroundColor Red
    Write-Host "  Tip: Right-click VSCode -> Run as Administrator" -ForegroundColor Yellow
}

# Kill all processes holding the production port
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

# --- 3. Start from frozen package ---
Write-Host "[2/3] Starting from release $ReleaseVersion..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $ProdPort

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
Start-Process -FilePath $VenvPython `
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
