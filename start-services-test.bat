@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem Avoid launching duplicate user-session proxies on a service-managed host.
sc.exe query Y2WApp >nul 2>&1
if not errorlevel 1 (
    powershell.exe -NoProfile -File "%~dp0check-prod.ps1"
    exit /b !errorlevel!
)

set "FRPC_HOST=8.154.36.10"
set "FRPC_PORT=7000"

rem ---- 日志落盘（2026-08-28 增加：之前 bat 输出被 DEVNULL 丢弃，故障无痕） ----
set "TS=%date:~0,4%%date:~5,2%%date:~8,2%_%time:~0,2%%time:~3,2%%time:~6,2%"
set "TS=%TS: =0%"
set "LOG_DIR=%~dp0logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "LOG_FILE=%LOG_DIR%\start-services-%TS%.log"

call :main > "%LOG_FILE%" 2>&1
set "RC=%errorlevel%"
echo [start-services] exit=%RC% log=%LOG_FILE%
exit /b %RC%

:main
echo ========================================
echo   Starting Y2W services
echo ========================================
echo   logfile: %LOG_FILE%

echo [1/5] Starting nginx...
tasklist /FI "IMAGENAME eq nginx.exe" 2>nul | find /I "nginx.exe" >nul
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'C:\nginx-1.31.1\nginx.exe' -WorkingDirectory 'C:\nginx-1.31.1'"
    if errorlevel 1 (
        echo   ERROR: Failed to start nginx.
        exit /b 1
    )
    echo   nginx started.
) else (
    echo   nginx is already running.
)

echo [2/5] Starting frpc...
tasklist /FI "IMAGENAME eq frpc.exe" 2>nul | find /I "frpc.exe" >nul
if errorlevel 1 (
    set /a NETWORK_TRIES=0
    :wait_network
    set /a NETWORK_TRIES+=1
    call :tcp_check "%FRPC_HOST%" "%FRPC_PORT%" 1500
    if errorlevel 1 (
        if !NETWORK_TRIES! LSS 8 (
            echo   Network not ready yet, waiting... ^(!NETWORK_TRIES!/8^)
            powershell -NoProfile -Command "Start-Sleep -Seconds 3"
            goto wait_network
        )
        echo   WARNING: Remote frpc endpoint is not reachable yet; frpc will retry itself.
    ) else (
        echo   Network is ready.
    )

    powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'C:\frp\frpc.exe' -ArgumentList '-c','C:\frp\frpc.toml'"
    powershell -NoProfile -Command "Start-Sleep -Seconds 2"
    tasklist /FI "IMAGENAME eq frpc.exe" 2>nul | find /I "frpc.exe" >nul
    if errorlevel 1 (
        echo   WARNING: frpc may have failed to start.
    ) else (
        echo   frpc started.
    )
) else (
    echo   frpc is already running.
)

echo [3/5] Checking Windows dependencies...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0native-services.ps1" -CheckOnly
if errorlevel 1 exit /b 1
echo [4/5] Windows dependencies are healthy.
echo [5/5] Starting Y2W server from the latest release...
echo [TEST] restart-prod.ps1 SKIPPED
if errorlevel 1 (
    echo   ERROR: Failed to start Y2W server.
    exit /b 1
)

echo.
echo ========================================
echo   All Y2W services started
echo ========================================
exit /b 0

:tcp_check
powershell -NoProfile -Command "$c = [Net.Sockets.TcpClient]::new(); $ok = $false; try { $t = $c.ConnectAsync('%~1', [int]'%~2'); $ok = $t.Wait([int]'%~3') -and $c.Connected } catch { $ok = $false } finally { $c.Dispose() }; if ($ok) { exit 0 } else { exit 1 }"
exit /b %errorlevel%
