# Y2W 开发后端启动脚本
# 用法: .\dev-backend.ps1
# 端口: 8001 (不影响生产端口 3000)
# 说明: 前台运行，终端输出可见，适合 agent 集成启动

$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$DevBackendPort = 8001

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W 开发后端 [DEV] 端口 $DevBackendPort" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. 停止旧进程 ---
Write-Host "[1/2] 停止旧进程..." -ForegroundColor Yellow

$oldProcess = Get-NetTCPConnection -LocalPort $DevBackendPort -ErrorAction SilentlyContinue
if ($oldProcess) {
    $oldProcess.OwningProcess | Sort-Object -Unique | ForEach-Object {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    }
    Write-Host "  已停止端口 $DevBackendPort 的进程" -ForegroundColor Green
    Start-Sleep -Seconds 2
} else {
    Write-Host "  未发现占用端口 $DevBackendPort 的进程" -ForegroundColor Gray
}

# --- 2. 启动后端 (前台运行, --reload) ---
Write-Host "[2/2] 启动后端 (端口 $DevBackendPort, --reload)..." -ForegroundColor Yellow

$env:Y2W_SERVER_PORT = $DevBackendPort

Write-Host "  后端开发服务: http://localhost:$DevBackendPort" -ForegroundColor Green
Write-Host "  日志: D:/d-work/data/logs/y2w/app_$DevBackendPort.log" -ForegroundColor White
Write-Host "  带 --reload，代码改动自动生效" -ForegroundColor Yellow
Write-Host ""

Set-Location $BackendDir
python -m uvicorn app.main:app --host 0.0.0.0 --port $DevBackendPort --reload