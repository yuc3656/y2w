@echo off
setlocal EnableExtensions EnableDelayedExpansion

set "WSL_DISTRO=Ubuntu-24.04"
set "MYSQL_HOST=127.0.0.1"
set "MYSQL_PORT=3306"
set "IKUU_PROXY_HOST=127.0.0.1"
set "IKUU_PROXY_PORT=7890"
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

echo [2.5/5] Checking WSL route for TUN hijack...
set "TUN_FLAG="
set "ROUTE_LINE="
wsl -d %WSL_DISTRO% -u root -- sh -c "ip route show default 2>/dev/null | grep '192\.168' | head -1" > "%TEMP%\y2w_route_check.txt" 2>nul
set /p ROUTE_LINE=<"%TEMP%\y2w_route_check.txt"
del "%TEMP%\y2w_route_check.txt" >nul 2>&1
if defined ROUTE_LINE (
    echo   TUN hijack detected: !ROUTE_LINE!
    set "TUN_FLAG=1"
) else (
    echo   WSL route normal.
)

echo [3/5] Waiting for iKuuuVPN proxy...
set /a VPN_TRIES=0
:wait_vpn
if defined TUN_FLAG (
    echo   TUN hijack detected -^> skip VPN wait, proxy unreachable under TUN.
    goto vpn_done
)
set /a VPN_TRIES+=1
call :tcp_check "%IKUU_PROXY_HOST%" "%IKUU_PROXY_PORT%" 1500
if errorlevel 1 (
    if !VPN_TRIES! GEQ 100 (
        echo   WARNING: iKuuuVPN proxy %IKUU_PROXY_HOST%:%IKUU_PROXY_PORT% is still unavailable after 5 minutes.
        echo   WSL network may not work correctly. Continuing anyway...
        goto vpn_done
    )
    echo   VPN proxy not ready yet, waiting... ^(!VPN_TRIES!/100^)
    powershell -NoProfile -Command "Start-Sleep -Seconds 3"
    goto wait_vpn
)
echo   iKuuuVPN proxy is available.
:vpn_done

echo [4/5] Restarting WSL and MySQL...
echo [TEST] wsl --shutdown SKIPPED
powershell -NoProfile -Command "Start-Sleep -Seconds 3"
set /a WSL_TRIES=0
:wsl_retry
set /a WSL_TRIES+=1
echo   Starting WSL attempt !WSL_TRIES!/5...
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'wsl.exe' -ArgumentList '-d','%WSL_DISTRO%','--exec','/usr/bin/sleep','infinity'"
powershell -NoProfile -Command "Start-Sleep -Seconds 8"
wsl -d %WSL_DISTRO% -u root -- true >nul 2>&1
if errorlevel 1 (
    if !WSL_TRIES! LSS 5 (
        echo   WSL not responding, retrying...
        goto wsl_retry
    )
    echo   ERROR: WSL failed to start after 5 attempts.
    exit /b 1
)
echo   WSL is up.

wsl -d %WSL_DISTRO% -u root -- systemctl start mysql
if errorlevel 1 (
    echo   ERROR: Failed to start MySQL inside WSL.
    exit /b 1
)

set /a MYSQL_TRIES=0
:wait_mysql
set /a MYSQL_TRIES+=1

call :tcp_check "%MYSQL_HOST%" "%MYSQL_PORT%" 1000
if errorlevel 1 (
    if !MYSQL_TRIES! GEQ 20 (
        echo   ERROR: MySQL did not become reachable at %MYSQL_HOST%:%MYSQL_PORT%.
        exit /b 1
    )
    echo   MySQL not ready yet, waiting... ^(!MYSQL_TRIES!/20^)
    powershell -NoProfile -Command "Start-Sleep -Seconds 1"
    goto wait_mysql
)
echo   MySQL is reachable from Windows at %MYSQL_HOST%:%MYSQL_PORT%.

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
