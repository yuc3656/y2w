# Restart only the frozen release. -Version selects a prepared release.
param([ValidatePattern('^\d{8}-\d{6}$')][string]$Version)
$ErrorActionPreference = "Stop"
$pointer = Join-Path $PSScriptRoot "release\current.txt"
function Invoke-Y2WRelease([string]$Version, [ref]$SwitchStarted) {
    $package = "$PSScriptRoot\release\packages\$Version"
    $backend = "$package\backend"
    $python = "$PSScriptRoot\.venv\Scripts\python.exe"
    foreach ($file in @($python,"$backend\app\main.py","$backend\config.yaml","$package\frontend\dist\index.html")) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing release file: $file" }
    }
    $managed = Get-Service -Name Y2WApp -ErrorAction SilentlyContinue
    $listener = Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue
    if ($listener -and $managed) {
        $svc = Get-CimInstance Win32_Service -Filter "Name='Y2WApp'"
        $worker = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($worker.ParentProcessId)"
        if ($svc.State -ne 'Running' -or $worker.Name -ne 'python.exe' -or
            $svc.ProcessId -notin @($worker.ParentProcessId, $parent.ParentProcessId)) {
            throw "Unexpected listener on port 3000"
        }
    } elseif ($listener) {
        $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
        if ($owner.CommandLine -notlike "*$python*" -or $owner.CommandLine -notmatch ' -m uvicorn app\.main:app .*--port 3000(\s|$)') {
            throw "Unexpected process on port 3000. No process stopped."
        }
        $old = Get-Process -Id $owner.ProcessId
    }
    & "$PSScriptRoot\native-services.ps1" -Backend $backend -RequireIdle:([bool]$listener)
    $request = "$PSScriptRoot\release\service-request.txt"
    $requested = $false
    try {
        if ($managed) {
            if ($managed.Status -ne 'Stopped') {
                Stop-Service -Name Y2WApp -ErrorAction Stop
                $managed.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(60))
            }
            if (Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue) {
                throw "Previous server did not stop"
            }
            $SwitchStarted.Value = $true
            [IO.File]::WriteAllText($request, $Version, [Text.Encoding]::ASCII)
            $requested = $true
            Start-Service -Name Y2WApp -ErrorAction Stop
        } else {
            if ($listener) {
                if ($old.HasExited) { throw "Production process changed during preflight" }
                Stop-Process -InputObject $old -ErrorAction Stop
                if (!$old.WaitForExit(10000)) { throw "Previous server did not stop" }
            }
            $previousPort = $env:Y2W_SERVER_PORT
            try {
                $env:Y2W_SERVER_PORT = '3000'
                $argsList = @("-m","uvicorn","app.main:app","--host","0.0.0.0","--port","3000")
                $server = Start-Process -FilePath $python -ArgumentList $argsList -WorkingDirectory $backend -WindowStyle Hidden -PassThru
            } finally { $env:Y2W_SERVER_PORT = $previousPort }
        }
        $deadline = (Get-Date).AddSeconds(120)
        do {
            Start-Sleep -Seconds 1
            if (($managed -and (Get-Service Y2WApp).Status -eq 'Stopped') -or (!$managed -and $server.HasExited)) { throw "Release $Version exited on startup. Check app_3000.log." }
            try {
                $health = Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/health" -TimeoutSec 3
                if ($health.status -eq "running") {
                    $page = Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/documents/libraries/shared?page_size=1" -TimeoutSec 5
                    if ($null -ne $page.total) {
                        if (!(Test-Path -LiteralPath "$backend\app\release_checks.py")) { break }
                        $ready = Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/ready" -TimeoutSec 5
                        if ($ready.status -eq 'ready') {
                            $entry = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:3000/" -TimeoutSec 5
                            $expected = [IO.File]::ReadAllBytes("$package\frontend\dist\index.html")
                            if ([Linq.Enumerable]::SequenceEqual([byte[]]$entry.RawContentStream.ToArray(), $expected)) { break }
                        }
                    }
                }
            } catch { Write-Verbose "Waiting for release $Version" }
            if ((Get-Date) -ge $deadline) { throw "Release $Version failed health checks. Check app_3000.log." }
        } while ($true)
        $active = Get-NetTCPConnection -LocalPort 3000 -State Listen
        if ($managed) {
            $service = Get-CimInstance Win32_Service -Filter "Name='Y2WApp'"
            $state = Join-Path (Split-Path -Parent $service.PathName.Trim('"')) "state\active.txt"
            if ($service.State -ne 'Running' -or (Get-Content $state -Raw).Trim() -ne "$Version $($active.OwningProcess)") {
                throw "Active service version or PID mismatch"
            }
        } elseif ($active.OwningProcess -ne $server.Id) {
            $child = Get-CimInstance Win32_Process -Filter "ProcessId=$($active.OwningProcess)"
            if ($child.ParentProcessId -ne $server.Id) { throw "Unexpected production listener" }
        }
        if (!(Test-Path -LiteralPath $pointer) -or (Get-Content -LiteralPath $pointer -Raw).Trim() -ne $Version) {
            $pending = "$pointer.$([guid]::NewGuid()).tmp"
            [IO.File]::WriteAllText($pending, $Version, [Text.Encoding]::ASCII)
            if (Test-Path -LiteralPath $pointer) { [IO.File]::Replace($pending,$pointer,[NullString]::Value) }
            else { [IO.File]::Move($pending,$pointer) }
        }
        Write-Host "Production $Version ready on port 3000 (PID $($active.OwningProcess))."
    } finally {
        if ($requested) { Remove-Item -LiteralPath $request -ErrorAction Stop }
    }
}

# The same lock covers both the attempted switch and any recovery.
$lock = [IO.File]::Open("$PSScriptRoot\release\deploy.lock", 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $previous = if (Test-Path -LiteralPath $pointer) { (Get-Content -LiteralPath $pointer -Raw).Trim() }
    if (!$Version) { $Version = $previous }
    if ($Version -notmatch '^\d{8}-\d{6}$') { throw "Invalid release version" }
    if ($previous -and $previous -ne $Version) {
        if ($previous -notmatch '^\d{8}-\d{6}$') { throw "Invalid rollback version" }
        $fallback = "$PSScriptRoot\release\packages\$previous"
        foreach ($file in @("backend\app\main.py","backend\config.yaml","backend\.env","frontend\dist\index.html")) {
            if (!(Test-Path -LiteralPath "$fallback\$file" -PathType Leaf)) { throw "Incomplete rollback package: $previous" }
        }
    }
    $started = $false
    try {
        Invoke-Y2WRelease $Version ([ref]$started)
    } catch {
        if (!$started -or !$previous -or $Version -eq $previous) { throw }
        $failure = $_.Exception.Message
        Write-Warning "Release $Version failed. Restoring $previous."
        $restoring = $false
        try {
            Invoke-Y2WRelease $previous ([ref]$restoring)
        } catch {
            throw "Release failed: $failure. Rollback to $previous also failed: $($_.Exception.Message)"
        }
        throw "Release failed: $failure. Restored and verified $previous."
    }
} finally {
    $lock.Dispose()
}
