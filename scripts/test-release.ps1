# Run the real deployment scripts in a temporary repository with simulated SCM and HTTP.
$ErrorActionPreference = 'Stop'
$fixture = @{}
$root = Split-Path -Parent $PSScriptRoot
$sandbox = Join-Path ([IO.Path]::GetTempPath()) ("y2w-deploy-" + [guid]::NewGuid().ToString("N"))
$release = "$sandbox\release"
$oldVersion = '20261201-010101'
$newVersion = '20261202-010101'
$oldPackage = "$release\packages\$oldVersion"
$newPackage = "$release\packages\$newVersion"
$pointer = "$release\current.txt"
$request = "$release\service-request.txt"

function Assert-ReleaseTest($condition, [string]$label) {
    if (!$condition) { throw "Release test failed: $label" }
}
function Get-Service {
    $svc = [pscustomobject]@{Status=$fixture.status}
    $svc | Add-Member ScriptMethod WaitForStatus { param($target,$timeout) }
    return $svc
}
function Get-NetTCPConnection {
    if ($fixture.status -eq 'Running') { [pscustomobject]@{OwningProcess=101} }
}
function Get-CimInstance($ClassName,$Filter) {
    if ($ClassName -eq 'Win32_Service') {
        return [pscustomobject]@{State=$fixture.status;ProcessId=100;PathName="$sandbox\fake.exe"}
    }
    return [pscustomobject]@{Name='python.exe';ParentProcessId=100}
}
function Stop-Service { $fixture.status = 'Stopped'; $fixture.stops++ }
function Start-Service {
    $fixture.active = (Get-Content -LiteralPath $request -Raw).Trim()
    $fixture.status = 'Running'
    if ($fixture.fault -eq 'crash' -and $fixture.active -eq $newVersion) { $fixture.status = 'Stopped' }
    $proc = if ($fixture.fault -eq 'pid' -and $fixture.active -eq $newVersion) { 999 } else { 101 }
    Set-Content -LiteralPath "$sandbox\state\active.txt" -Value "$($fixture.active) $proc"
}
function Get-Date { return $fixture.now }
function Start-Sleep { $fixture.now = $fixture.now.AddSeconds(121) }
function Invoke-RestMethod($Uri) {
    if ($Uri -like '*/api/health') { return @{status='running'} }
    if ($Uri -like '*/api/ready') {
        if ($fixture.fault -eq 'storage') { return @{status='unavailable'} }
        return @{status='ready'}
    }
    return @{total=1}
}
function Invoke-WebRequest([switch]$UseBasicParsing, $Uri) {
    $body = if ($fixture.fault -eq 'stale') { 'wrong' } else { $fixture.active }
    return @{RawContentStream=[IO.MemoryStream]::new([Text.Encoding]::ASCII.GetBytes($body))}
}

New-Item -ItemType Directory -Path $sandbox | Out-Null
try {
    Copy-Item -LiteralPath "$root\restart-prod.ps1" -Destination $sandbox
    Set-Content -LiteralPath "$sandbox\native-services.ps1" -Value 'param($Backend,[switch]$RequireIdle)
        if ($RequireIdle -and $fixture.fault -eq "busy") { throw "busy" }'
    New-Item -ItemType Directory -Path "$sandbox\state","$sandbox\.venv\Scripts" | Out-Null
    New-Item -ItemType File -Path "$sandbox\.venv\Scripts\python.exe" | Out-Null
    foreach ($v in @($oldVersion,$newVersion)) {
        $pkg = "$release\packages\$v"
        New-Item -ItemType Directory -Path "$pkg\frontend\dist\assets","$pkg\backend\app" -Force | Out-Null
        New-Item -ItemType File -Path "$pkg\backend\app\main.py","$pkg\backend\config.yaml","$pkg\backend\.env" | Out-Null
        [IO.File]::WriteAllText("$pkg\frontend\dist\index.html",$v)
    }
    New-Item -ItemType File -Path "$newPackage\backend\app\release_checks.py" | Out-Null
    [IO.File]::WriteAllText($pointer,$oldVersion)
    foreach ($file in @("TaskDetailView-4SFwYxcp.js","TaskDetailView-DfWXgh1f.css","unsafe.txt","skip-12345678.js.map")) {
        New-Item -ItemType File -Path "$oldPackage\frontend\dist\assets\$file" | Out-Null
    }
    & "$PSScriptRoot\prepare-assets.ps1" -Package $newPackage -ReleaseRoot $release
    $copied = @(Get-ChildItem "$newPackage\frontend\previous-assets" -File)
    Assert-ReleaseTest ($copied.Count -eq 2 -and $copied.Name -contains 'TaskDetailView-4SFwYxcp.js' -and
        $copied.Name -contains 'TaskDetailView-DfWXgh1f.css') 'previous assets'
    foreach ($case in @('busy','crash','storage','stale','pid','success')) {
        $fixture.fault = $case
        $fixture.active = $oldVersion
        $fixture.status = 'Running'
        $fixture.stops = 0
        $fixture.now = [datetime]::Now
        $failure = ''
        try { & "$sandbox\restart-prod.ps1" -Version $newVersion }
        catch { $failure = $_.Exception.Message }
        if ($case -eq 'success') {
            Assert-ReleaseTest (!$failure -and $fixture.active -eq $newVersion) "success $failure"
        } elseif ($case -eq 'busy') {
            Assert-ReleaseTest ($fixture.stops -eq 0 -and $failure -eq 'busy') "preflight $failure"
        } else {
            Assert-ReleaseTest ($failure -like "*Restored and verified $oldVersion*" -and
                $fixture.active -eq $oldVersion) "$case $failure"
        }
        Assert-ReleaseTest ($fixture.status -eq 'Running' -and
            (Get-Content -LiteralPath $pointer -Raw).Trim() -eq $fixture.active -and
            !(Test-Path -LiteralPath $request)) "state after $case"
        Write-Host "PASS $case"
    }
} finally {
    $actual = (Resolve-Path -LiteralPath $sandbox).Path
    if ([IO.Path]::GetFullPath($sandbox) -eq $actual -and (Split-Path -Leaf $actual) -match '^y2w-deploy-[a-f0-9]{32}$' -and
        (Split-Path -Parent $actual) -eq [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')) {
        Remove-Item -LiteralPath $actual -Recurse -Force
    }
}
