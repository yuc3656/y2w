# Run the isolated release regression suite. -MySqlD enables disposable MySQL integration tests.
param([string]$MySqlD)
$ErrorActionPreference = 'Stop'
$python = "$PSScriptRoot\.venv\Scripts\python.exe"
if ($MySqlD) { $MySqlD = (Resolve-Path -LiteralPath $MySqlD).Path }
$testRoot = "$PSScriptRoot\frontend\.verify\isolated"
$overrides = @{
    PYTHONUTF8='1'; PYTHONPATH="$PSScriptRoot\backend"; Y2W_DB_HOST='127.0.0.1'; Y2W_DB_PORT='1'
    Y2W_CONFIG="$PSScriptRoot\backend\config.yaml"; Y2W_DB_DATABASE='offline_tests'
    Y2W_TEST_MYSQL_URL=$null; Y2W_TEST_MIGRATION_URL=$null; Y2W_TEST_STARTUP_URL=$null
    Y2W_SERVER_PORT='13807'; Y2W_STORAGE_BASE_PATH=$testRoot.Replace('\','/')
    Y2W_LOG_DIR=($testRoot.Replace('\','/')+'/logs'); Y2W_SEARCH_URL='http://127.0.0.1:1'
}
$previous = @{}
function Invoke-RegressionStep([string]$Command, [string[]]$Arguments) {
    Write-Host ">>> $Command $Arguments"
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Failed: $Command $Arguments ($LASTEXITCODE)" }
}
Push-Location "$PSScriptRoot\backend"
try {
    foreach ($key in $overrides.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $overrides[$key])
    }
    Invoke-RegressionStep ruff @('check','app','tests','../scripts/test_mysql.py','--select','F821')
    if ($MySqlD) {
        Invoke-RegressionStep $python @('../scripts/test_mysql.py',$MySqlD)
    } else {
        Write-Warning 'Skipping MySQL integration tests. Use -MySqlD to include them.'
        Invoke-RegressionStep $python @('-m','unittest','discover','-s','tests','-v')
    }
    Invoke-RegressionStep $python @('-m','app.scripts.check_language')
    Invoke-RegressionStep $python @('tests/offline_ui.py','--agent')
    Invoke-RegressionStep powershell.exe @('-NoProfile','-ExecutionPolicy','Bypass','-File',"$PSScriptRoot\scripts\test-release.ps1")
    Set-Location "$PSScriptRoot\frontend"
    Invoke-RegressionStep npm.cmd @('run','themes:audit')
    Invoke-RegressionStep npm.cmd @('run','verify:races')
    Set-Location "$PSScriptRoot\backend"
    Invoke-RegressionStep $python @('tests/offline_ui.py')
    Write-Host 'Regression suite passed.'
} finally {
    foreach ($key in $previous.Keys) { [Environment]::SetEnvironmentVariable($key, $previous[$key]) }
    Pop-Location
}
