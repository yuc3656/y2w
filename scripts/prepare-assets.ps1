# Copy only the last verified Vite assets. Never copy HTML, config or older fallback directories.
param(
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$ReleaseRoot
)
$ErrorActionPreference = 'Stop'
$pointer = Join-Path $ReleaseRoot 'current.txt'
if (!(Test-Path -LiteralPath $pointer)) { return }
$previous = (Get-Content -LiteralPath $pointer -Raw).Trim()
if ($previous -notmatch '^\d{8}-\d{6}$') { throw 'Invalid previous release pointer' }
$source = Join-Path $ReleaseRoot "packages\$previous\frontend\dist\assets"
$destination = Join-Path $Package 'frontend\previous-assets'
New-Item -ItemType Directory -Path $destination | Out-Null
foreach ($asset in Get-ChildItem -LiteralPath $source -File) {
    if ($asset.Name -notmatch '-[a-zA-Z0-9_-]{8,}\.(js|css|woff2?|ttf|svg|png|jpe?g|webp|gif|wasm)$') { continue }
    if ($asset.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
    if (Test-Path -LiteralPath (Join-Path $Package "frontend\dist\assets\$($asset.Name)")) { continue }
    Copy-Item -LiteralPath $asset.FullName -Destination $destination
}
[IO.File]::WriteAllText((Join-Path $Package 'frontend\previous.txt'), $previous, [Text.Encoding]::ASCII)
