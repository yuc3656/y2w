# Prepare a complete package before touching production.
param([switch]$PrepareOnly)
$ErrorActionPreference = "Stop"
$version = Get-Date -Format "yyyyMMdd-HHmmss"
$package = "$PSScriptRoot\release\packages\$version"
$backend = "$package\backend"
if (Test-Path -LiteralPath $package) { throw "Package already exists: $package" }
New-Item -ItemType Directory -Path $backend -Force | Out-Null
Push-Location "$PSScriptRoot\frontend"
try {
    & npm.cmd run build -- --outDir "$package\frontend\dist"
    if ($LASTEXITCODE -or !(Test-Path "$package\frontend\dist\index.html")) { throw "Frontend build failed" }
} finally { Pop-Location }
& "$PSScriptRoot\scripts\prepare-assets.ps1" -Package $package -ReleaseRoot "$PSScriptRoot\release"
foreach ($file in @("config.yaml",".env","requirements.txt")) {
    Copy-Item -LiteralPath "$PSScriptRoot\backend\$file" -Destination $backend
}
& robocopy.exe "$PSScriptRoot\backend\app" "$backend\app" /E /XD __pycache__ /XF *.pyc /R:1 /W:1 /NFL /NDL /NJH /NJS
if ($LASTEXITCODE -ge 8 -or !(Test-Path "$backend\app\main.py")) { throw "Backend copy failed" }
$global:LASTEXITCODE = 0
Write-Host "Prepared release $version"
if (!$PrepareOnly) { & "$PSScriptRoot\restart-prod.ps1" -Version $version }
