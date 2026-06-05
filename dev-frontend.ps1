# Y2W 开发前端启动脚本
# 用法: .\dev-frontend.ps1
# 端口: 3001 (API 代理 -> 后端 8001)
# 说明: 前台运行，终端输出可见，适合 agent 集成启动

$ProjectRoot = $PSScriptRoot
$FrontendDir = Join-Path $ProjectRoot "frontend"
$DevFrontendPort = 3001
$DevBackendPort = 8001

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Y2W 开发前端 [DEV] 端口 $DevFrontendPort" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# --- 1. 停止旧进程 ---
Write-Host "[1/2] 停止旧进程..." -ForegroundColor Yellow

$oldProcess = Get-NetTCPConnection -LocalPort $DevFrontendPort -ErrorAction SilentlyContinue
if ($oldProcess) {
    $oldProcess.OwningProcess | Sort-Object -Unique | ForEach-Object {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    }
    Write-Host "  已停止端口 $DevFrontendPort 的进程" -ForegroundColor Green
    Start-Sleep -Seconds 2
} else {
    Write-Host "  未发现占用端口 $DevFrontendPort 的进程" -ForegroundColor Gray
}

# --- 2. 启动前端 (前台运行, vite dev) ---
Write-Host "[2/2] 启动前端 (端口 $DevFrontendPort, API 代理 -> 端口 $DevBackendPort)..." -ForegroundColor Yellow

$env:VITE_API_PORT = $DevBackendPort
$env:VITE_DEV_PORT = $DevFrontendPort

Write-Host "  前端开发服务: http://localhost:$DevFrontendPort" -ForegroundColor Green
Write-Host "  API 代理指向: http://localhost:$DevBackendPort" -ForegroundColor White
Write-Host "  Vite HMR，Vue 组件改动瞬间生效" -ForegroundColor Yellow
Write-Host ""

Set-Location $FrontendDir
npm run dev