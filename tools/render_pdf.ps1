<#
.SYNOPSIS
    Thin PowerShell wrapper forwarding page rendering (Auto-QA) and final searchable PDF assembly to pdf_translator.exe.
.DESCRIPTION
    Provides -Action Render (erase original text, draw NFC Vietnamese, emit Auto-QA warnings + preview) and
    -Action BuildPdf (sequential low-RAM PyMuPDF assembly with searchable Vietnamese layer and safe cleanup).
    Compatible with Windows PowerShell 5.1 and PowerShell 7+.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Render', 'BuildPdf')]
    [string]$Action,

    [string]$WorkDir = 'work',
    [string]$Pages = '',

    [ValidateRange(400, 4000)]
    [int]$PreviewMaxPx = 1600,

    [string]$OutPdfPath = '',

    [ValidateRange(1, 100)]
    [int]$JpegQuality = 92,

    [switch]$NoSearchable,
    [string]$CleanDir = ''
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$pathGuardsScript = Join-Path $PSScriptRoot '_path_guards.ps1'
$pathGuardsItem = Get-Item -LiteralPath $pathGuardsScript -Force -ErrorAction SilentlyContinue
if (-not $pathGuardsItem -or $pathGuardsItem.PSIsContainer) {
    throw "Required helper script not found: $pathGuardsScript"
}
if ((($pathGuardsItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) -and ($pathGuardsItem.LinkType -in @('SymbolicLink', 'Junction'))) {
    throw "Refusing to dot-source symlink/junction: $pathGuardsScript"
}
. $pathGuardsScript

if ($Action -eq 'Render') {
    $exeArgs = @(
        '--mode', 'render',
        "--work-dir=$WorkDir",
        "--preview-max-px=$PreviewMaxPx"
    )
    if ($Pages -and $Pages.Trim()) {
        $exeArgs += "--pages=$Pages"
    }
    Invoke-PdfTranslatorExe -Arguments $exeArgs
} else {
    if (-not $OutPdfPath -or -not $OutPdfPath.Trim()) {
        throw '-OutPdfPath is required for -Action BuildPdf.'
    }
    $exeArgs = @(
        '--mode', 'build-pdf',
        "--work-dir=$WorkDir",
        "--out-pdf=$OutPdfPath",
        "--quality=$JpegQuality"
    )
    if ($NoSearchable) {
        $exeArgs += '--no-searchable'
    }
    if ($CleanDir -and $CleanDir.Trim()) {
        $exeArgs += "--clean-dir=$CleanDir"
    }
    Invoke-PdfTranslatorExe -Arguments $exeArgs
}
