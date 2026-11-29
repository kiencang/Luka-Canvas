<#
.SYNOPSIS
    Runs Luka-Canvas PowerShell tests and (optionally) Python unit tests.
#>
param(
    [switch]$IncludePython
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent

if ($IncludePython) {
    Write-Host '=== Running Python unit tests ==='
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    Push-Location $repoRoot
    try {
        python -m unittest discover -s tests -p "test_*.py" -v
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally {
        Pop-Location
    }
}

Write-Host "=== Running PowerShell tests ($($PSVersionTable.PSEdition) $($PSVersionTable.PSVersion)) ==="
& (Join-Path $PSScriptRoot 'test_powershell.ps1')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
