# Y2W certificate sync - pull www.ai-y2w.com cert from the cloud server and reload local nginx when changed
# Run by the Windows scheduled task every 12 hours
# Manual: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\sync-cert.ps1
# NOTE: keep this file pure ASCII - Windows PowerShell 5.1 decodes non-BOM UTF-8 as ANSI
# and multi-byte comments can swallow line breaks and break the script.

$ErrorActionPreference = "Stop"

$CertDir = "D:\d-work\data\certs\y2w"
$LogFile = "D:\d-work\data\logs\y2w\cert-sync.log"
$NginxDir = "C:\nginx-1.31.1"
$Remote = ""  # built from Y2W_ECS_HOST in backend/.env; never hardcode the server address here
$Tmp = Join-Path $env:TEMP "y2w-cert-sync"

New-Item -ItemType Directory -Force -Path $CertDir, (Split-Path $LogFile), $Tmp | Out-Null

function Write-Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
    Write-Host $line
}

try {
    $EnvFile = Join-Path (Split-Path $PSScriptRoot) "backend\.env"
    $EcsHost = $env:Y2W_ECS_HOST
    if (-not $EcsHost -and (Test-Path $EnvFile)) {
        foreach ($line in Get-Content $EnvFile -Encoding UTF8) {
            if ($line -match '^\s*Y2W_ECS_HOST\s*=\s*(.+)$') { $EcsHost = $Matches[1].Trim(); break }
        }
    }
    if (-not $EcsHost) {
        Write-Log "missing Y2W_ECS_HOST in backend/.env; cannot sync certificate"
        exit 1
    }
    $Remote = "root@${EcsHost}:/etc/letsencrypt/live/www.ai-y2w.com"

    $sshOpts = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=accept-new")
    & scp @sshOpts "$Remote/fullchain.pem" (Join-Path $Tmp "fullchain.pem") 2>$null
    & scp @sshOpts "$Remote/privkey.pem" (Join-Path $Tmp "privkey.pem") 2>$null

    $changed = $false
    foreach ($f in @("fullchain.pem", "privkey.pem")) {
        $newPath = Join-Path $Tmp $f
        $oldPath = Join-Path $CertDir $f
        $newHash = (Get-FileHash $newPath -Algorithm SHA256).Hash
        $oldHash = if (Test-Path $oldPath) { (Get-FileHash $oldPath -Algorithm SHA256).Hash } else { "" }
        if ($newHash -ne $oldHash) {
            Copy-Item $newPath $oldPath -Force
            $changed = $true
            Write-Log "certificate updated: $f"
        }
    }

    if ($changed) {
        Push-Location $NginxDir
        try { & .\nginx.exe -s reload 2>&1 | Out-Null; Write-Log "local nginx reloaded" }
        finally { Pop-Location }
    } else {
        Write-Log "certificate unchanged, skip"
    }
} catch {
    Write-Log "sync failed: $_"
    exit 1
} finally {
    Remove-Item $Tmp -Recurse -Force -ErrorAction SilentlyContinue
}
