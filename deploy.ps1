# Y2W 一键部署脚本（生产环境）
# 用法: .\deploy.ps1
# 功能: 停止旧服务 → 构建前端 → 启动后端(含前端静态) → 健康检查

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"

# 生产端口（前后端同端口）
$BackendPort = 3000

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W 一键部署 [PROD mode]" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. 停止旧进程 ---
Write-Host "[1/4] 停止旧服务..." -ForegroundColor Yellow

$oldConnections = Get-NetTCPConnection -LocalPort $BackendPort -ErrorAction SilentlyContinue
if ($oldConnections) {
    $oldPids = $oldConnections.OwningProcess | Sort-Object -Unique
    foreach ($pid in $oldPids) {
        $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
        if ($proc) {
            Stop-Process -Id $pid -Force
            Write-Host "  已停止进程 PID=$pid ($($proc.ProcessName))" -ForegroundColor Green
        }
    }
    Start-Sleep -Seconds 2
} else {
    Write-Host "  未发现占用端口 $BackendPort 的进程" -ForegroundColor Gray
}

# --- 2. 构建前端 ---
Write-Host "[2/4] 构建前端..." -ForegroundColor Yellow
Push-Location $FrontendDir
npm run build
if ($LASTEXITCODE -ne 0) {
    Write-Host "  前端构建失败！部署中止。" -ForegroundColor Red
    Pop-Location
    exit 1
}
Pop-Location
Write-Host "  前端构建完成" -ForegroundColor Green

# --- 3. 启动后端（含前端静态服务） ---
Write-Host "[3/4] 启动后端 (端口 $BackendPort, 含前端静态)..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $BackendPort

Start-Process -FilePath "python" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $BackendPort `
    -WorkingDirectory $BackendDir `
    -WindowStyle Hidden

Start-Sleep -Seconds 3

# --- 4. 健康检查 ---
Write-Host "[4/4] 健康检查..." -ForegroundColor Yellow

$maxRetries = 5
$healthy = $false
for ($i = 1; $i -le $maxRetries; $i++) {
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:$BackendPort/api/health" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
        if ($response.StatusCode -eq 200) {
            $healthy = $true
            Write-Host "  健康检查通过！（前端+后端同端口）" -ForegroundColor Green
            break
        }
    } catch {
        Write-Host "  等待服务启动... ($i/$maxRetries)" -ForegroundColor Gray
        Start-Sleep -Seconds 2
    }
}

if (-not $healthy) {
    Write-Host "  健康检查失败！请检查日志。" -ForegroundColor Red
    $newConns = Get-NetTCPConnection -LocalPort $BackendPort -ErrorAction SilentlyContinue
    if ($newConns) {
        $newConns.OwningProcess | Sort-Object -Unique | ForEach-Object {
            Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
        }
    }
    Write-Host "  已回滚（停止新启动的进程）" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  部署完成！" -ForegroundColor Green
Write-Host "  访问: http://localhost:$BackendPort" -ForegroundColor White
Write-Host "  (前端+后端同端口，无需单独前端服务)" -ForegroundColor Gray
Write-Host "  日志: D:/d-work/data/logs/y2w/app_$BackendPort.log" -ForegroundColor White
Write-Host "========================================" -ForegroundColor Cyan