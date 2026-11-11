# Y2W DDNS - every 5 minutes, detect the local stable IPv6 and update the Aliyun AAAA record when it changes
# Run by the Windows scheduled task Y2W-DDNS; safe to run manually for troubleshooting
# NOTE: keep this file pure ASCII - Windows PowerShell 5.1 decodes non-BOM UTF-8 as ANSI
# and multi-byte comments can swallow line breaks and break the script.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Python = "C:\Users\yuc36\AppData\Local\Python\pythoncore-3.14-64\python.exe"
$Script = Join-Path $PSScriptRoot "alidns_ddns.py"
$Log = "D:\d-work\data\logs\y2w\ddns.log"

New-Item -ItemType Directory -Force -Path (Split-Path $Log) | Out-Null
$env:PYTHONIOENCODING = "utf-8"
$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

try {
    $out = & $Python $Script update 2>&1 | Out-String
    $line = "[$stamp] $($out.Trim())"
    # Retry once on a transient "file in use" when two instances write the log concurrently;
    # a log conflict must never be reported as a DDNS failure.
    try {
        Add-Content -Path $Log -Value $line -Encoding UTF8 -ErrorAction Stop
    } catch {
        Start-Sleep -Milliseconds 400
        Add-Content -Path $Log -Value $line -Encoding UTF8 -ErrorAction SilentlyContinue
    }
} catch {
    Add-Content -Path $Log -Value "[$stamp] failed: $_" -Encoding UTF8 -ErrorAction SilentlyContinue
    exit 1
}
