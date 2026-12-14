# Manage existing Windows stores. Never initialize an empty database.
param(
    [string]$Backend = "$PSScriptRoot\backend",
    [string]$WorkRoot = "D:\d-work",
    [int]$MySqlPort = 3306,
    [int]$SearchPort = 7700,
    [switch]$CheckOnly,
    [switch]$RequireIdle
)
$ErrorActionPreference = "Stop"
$data = "$WorkRoot\database"
$mysql = "$WorkRoot\services\mysql-8.0.46-winx64\bin\mysqld.exe"
$search = "$WorkRoot\services\meilisearch-1.50.0\meilisearch.exe"
$python = "$PSScriptRoot\.venv\Scripts\python.exe"

function Test-NativeListener([int]$Port, [string]$Exe) {
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if (!$listeners.Count) { return $false }
    foreach ($item in $listeners) {
        if ($item.LocalAddress -ne "127.0.0.1" -or (Get-Process -Id $item.OwningProcess).Path -ne $Exe) {
            throw "Unexpected listener on port $Port"
        }
    }
    return $true
}

foreach ($file in @($mysql,$search,"$data\mysql\auto.cnf","$data\meilisearch\data.ms\VERSION","$data\my.ini")) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing native service file: $file" }
}
if (!(Select-String -LiteralPath "$data\my.ini" -Pattern "^port=$MySqlPort$" -Quiet)) {
    throw "MySQL port mismatch in my.ini"
}
Push-Location $Backend
try {
    if (!(Test-NativeListener $MySqlPort $mysql) -and !$CheckOnly) {
        Start-Process -WindowStyle Hidden -FilePath $mysql -WorkingDirectory $data -ArgumentList ('--defaults-file="' + $data + '\my.ini"')
    }
    if (!(Test-NativeListener $SearchPort $search) -and !$CheckOnly) {
        $previous = $env:MEILI_MASTER_KEY
        try {
            $env:MEILI_MASTER_KEY = & $python -c "from app.config import settings; print(settings.search.api_key)"
            if ($LASTEXITCODE -or !$env:MEILI_MASTER_KEY) { throw "Search configuration unavailable" }
            Start-Process -WindowStyle Hidden -FilePath $search -WorkingDirectory "$data\meilisearch" -ArgumentList "--no-analytics","--http-addr","127.0.0.1:$SearchPort","--db-path","data.ms","--max-indexing-threads","4"
        } finally { $env:MEILI_MASTER_KEY = $previous }
    }
    $deadline = (Get-Date).AddSeconds(75)
    while (!(Test-NativeListener $MySqlPort $mysql) -or !(Test-NativeListener $SearchPort $search)) {
        if ($CheckOnly -or (Get-Date) -ge $deadline) { throw "Native services unavailable" }
        Start-Sleep -Seconds 1
    }
    $checkArgs = @($MySqlPort,$SearchPort,"$data\mysql")
    if ($RequireIdle) { $checkArgs += 'idle' }
    & $python "$PSScriptRoot\scripts\check_native.py" @checkArgs
    if ($LASTEXITCODE) { throw "Native dependency check failed" }
    Write-Host "Windows MySQL ($MySqlPort) and Meilisearch ($SearchPort) ready."
} finally { Pop-Location }
