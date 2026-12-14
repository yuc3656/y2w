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

# With SCM-managed instances, never launch a second process on the same store.
$managed = $false
if ($MySqlPort -eq 3306 -and $SearchPort -eq 7700) {
    $registered = @(Get-Service -Name MySQLY2W,Y2WMeili -ErrorAction SilentlyContinue)
    if ($registered.Count -eq 1) { throw "Incomplete Y2W service registration" }
    $managed = $registered.Count -eq 2
}

function Test-NativeListener([int]$Port, [string]$Exe) {
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if (!$listeners.Count) { return $false }
    foreach ($item in $listeners) {
        if ($managed) {
            $name = if ($Port -eq $MySqlPort) { "MySQLY2W" } else { "Y2WMeili" }
            $svc = Get-CimInstance Win32_Service -Filter "Name='$name'"
            if ($svc.State -ne 'Running') { return $false }
            # A non-admin caller may not see ExecutablePath for LocalService.
            $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($item.OwningProcess)"
            if (!$process -or $process.Name -ne (Split-Path $Exe -Leaf) -or
                $svc.ProcessId -notin @($process.ProcessId,$process.ParentProcessId) -or
                ($process.ExecutablePath -and $process.ExecutablePath -ne $Exe)) {
                throw "Listener on port $Port does not belong to $name"
            }
        } elseif ((Get-Process -Id $item.OwningProcess).Path -ne $Exe) {
            throw "Unexpected listener on port $Port"
        }
        if ($item.LocalAddress -ne "127.0.0.1") {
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
    if (!$managed -and !(Test-NativeListener $MySqlPort $mysql) -and !$CheckOnly) {
        Start-Process -WindowStyle Hidden -FilePath $mysql -WorkingDirectory $data -ArgumentList ('--defaults-file="' + $data + '\my.ini"')
    }
    if (!$managed -and !(Test-NativeListener $SearchPort $search) -and !$CheckOnly) {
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
