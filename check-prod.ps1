# Read-only deployment check. Optional HTTPS origin exercises the public route.
param([uri]$PublicOrigin)
$ErrorActionPreference = 'Stop'
$names = @('MySQLY2W','Y2WMeili','Y2WApp','Y2WNginx','Y2WFrpc')
$services = Get-CimInstance Win32_Service -Filter (($names | ForEach-Object { "Name='$_'" }) -join ' OR ')
$services | Select-Object Name,State,StartMode,ProcessId | Format-Table | Out-Host
foreach ($name in $names) {
    $svc = $services | Where-Object Name -eq $name
    if ($svc.State -ne 'Running' -or $svc.StartMode -ne 'Auto') {
        throw "Check service $name in services.msc"
    }
}
$version = (Get-Content "$PSScriptRoot\release\current.txt" -Raw).Trim()
$backend = "$PSScriptRoot\release\packages\$version\backend"
& "$PSScriptRoot\native-services.ps1" -Backend $backend -CheckOnly
$app = $services | Where-Object Name -eq 'Y2WApp'
$state = Join-Path (Split-Path -Parent $app.PathName.Trim('"')) 'state\active.txt'
$server = (Get-NetTCPConnection -LocalPort 3000 -State Listen).OwningProcess
if ((Get-Content $state -Raw).Trim() -ne "$version $server" -or (Get-Process -Id $server).SessionId -ne 0) {
    throw "Y2W listener is not the expected service release ($version)"
}
$frpc = $services | Where-Object Name -eq 'Y2WFrpc'
$client = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($frpc.ProcessId) AND Name='frpc.exe'"
if (!$client -or !(Get-NetTCPConnection -OwningProcess $client.ProcessId -State Established -ErrorAction SilentlyContinue)) {
    throw 'FRPC has no established connection'
}
$origins = @('http://127.0.0.1:3000','http://127.0.0.1:80')
if ($PublicOrigin) {
    if ($PublicOrigin.Scheme -ne 'https') { throw 'Expected an HTTPS origin' }
    $origins += $PublicOrigin.GetLeftPart([UriPartial]::Authority)
}
foreach ($origin in $origins) {
    $health = Invoke-RestMethod -Uri "$origin/api/health" -TimeoutSec 10
    if ($health.status -ne 'running') { throw "Health check failed at $origin" }
    if (Test-Path -LiteralPath "$backend\app\release_checks.py") {
        $ready = Invoke-RestMethod -Uri "$origin/api/ready" -TimeoutSec 10
        if ($ready.status -ne 'ready') { throw "Readiness check failed at $origin" }
    }
    $page = Invoke-RestMethod -Uri "$origin/api/documents/libraries/shared?page_size=1" -TimeoutSec 10
    if ($null -eq $page.total) { throw "Library check failed at $origin" }
    Write-Host "$origin OK (health and library)"
}
Write-Host "Production $version ready."
