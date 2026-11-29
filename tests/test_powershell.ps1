<#
.SYNOPSIS
    PowerShell 5.1 & 7+ smoke and security guard tests for Luka-Canvas wrappers.
#>
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$repoRoot = Split-Path $PSScriptRoot -Parent
$toolsDir = Join-Path $repoRoot 'tools'
. (Join-Path $toolsDir '_path_guards.ps1')

$script:passed = 0
$script:failed = 0

function Invoke-TestCase {
    param([string]$Name, [scriptblock]$Body)
    try {
        & $Body
        $script:passed++
        Write-Host "[PASS] $Name"
    } catch {
        $script:failed++
        Write-Host "[FAIL] $Name -> $($_.Exception.Message)" -ForegroundColor Red
    }
}

function Assert-True {
    param([bool]$Cond, [string]$Msg)
    if (-not $Cond) { throw "Assertion failed: $Msg" }
}

function Assert-Throws {
    param([scriptblock]$Body, [string]$ExpectedPattern, [string]$Msg)
    $threw = $false
    try {
        & $Body
    } catch {
        $threw = $true
        if ($ExpectedPattern -and ($_.Exception.Message -notmatch $ExpectedPattern)) {
            throw "Unexpected error ($Msg): '$($_.Exception.Message)' did not match '$ExpectedPattern'"
        }
    }
    if (-not $threw) { throw "Expected exception ($Msg) but none was thrown." }
}

Invoke-TestCase 'Assert-LocalNoUncPath blocks UNC and NTFS ADS while allowing local paths' {
    foreach ($bad in @('\\server\share\doc.pdf', '//server/share/doc.pdf', 'file://server/share/doc.pdf', 'output\doc.pdf:evil.exe')) {
        Assert-Throws { Assert-LocalNoUncPath -PathValue $bad -ParamName 'Test' } 'Refusing' "Should block $bad"
    }
    Assert-LocalNoUncPath -PathValue 'C:\Users\Test\doc.pdf' -ParamName 'Test'
    Assert-LocalNoUncPath -PathValue 'work\pages' -ParamName 'Test'
}

Invoke-TestCase 'ConvertTo-NativeArgument doubles trailing backslashes when whitespace present' {
    Assert-True ((ConvertTo-NativeArgument -Value 'C:\my dir\') -eq 'C:\my dir\\') 'Trailing backslash with space'
    Assert-True ((ConvertTo-NativeArgument -Value 'C:\nospace\') -eq 'C:\nospace\') 'No space unchanged'
}

Invoke-TestCase 'Wrapper scripts pass PowerShell syntax check and validate required params' {
    foreach ($s in @('prepare_pdf.ps1', 'render_pdf.ps1', 'build_tool.ps1', 'fetch_tesseract.ps1')) {
        $p = Join-Path $toolsDir $s
        $tokens = $null; $errs = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$tokens, [ref]$errs)
        Assert-True ($errs.Count -eq 0) "$s syntax errors: $($errs -join '; ')"
    }
    Assert-Throws { & (Join-Path $toolsDir 'prepare_pdf.ps1') -WorkDir 'work' } 'Either -PdfPath or -TranscriptPath' 'Missing PDF input'
    Assert-Throws { & (Join-Path $toolsDir 'render_pdf.ps1') -Action BuildPdf -WorkDir 'work' } '-OutPdfPath is required' 'Missing OutPdfPath'
}

$exePath = Join-Path $toolsDir 'pdf_translator\pdf_translator.exe'
if (Test-Path -LiteralPath $exePath -PathType Leaf) {
    Invoke-TestCase 'Built pdf_translator.exe runs --help via Invoke-PdfTranslatorExe' {
        $out = Invoke-PdfTranslatorExe -Arguments @('--help') | Out-String
        Assert-True ($out -match 'prepare' -and $out -match 'build-pdf') 'Expected CLI help output'
    }
} else {
    Write-Host '[SKIP] pdf_translator.exe not built yet (run tools\build_tool.ps1 to enable EXE integration test)'
}

Write-Host ("`nSummary: {0} passed, {1} failed" -f $script:passed, $script:failed)
if ($script:failed -gt 0) { exit 1 }
exit 0
