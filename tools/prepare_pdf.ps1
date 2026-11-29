<#
.SYNOPSIS
    Thin PowerShell wrapper forwarding Phase 1 PDF preparation and region OCR to pdf_translator.exe.
.DESCRIPTION
    Supports -Action Prepare (default: render 250 DPI pages, JPEG previews, vector barriers, and hybrid
    Native + Tesseract OCR spans) and -Action OcrRegion (zoomed 2x OCR on one cropped region, optionally probing
    90/270 degree rotations). Compatible with Windows PowerShell 5.1 and PowerShell 7+.
#>
param(
    [ValidateSet('Prepare', 'OcrRegion')]
    [string]$Action = 'Prepare',

    [string]$PdfPath = '',
    [string]$TranscriptPath = '',
    [string]$WorkDir = 'work',

    [ValidateRange(72, 600)]
    [int]$Dpi = 250,

    [ValidateRange(400, 4000)]
    [int]$PreviewMaxPx = 1600,

    [string]$Pages = '',
    [switch]$ForceOcr,

    [ValidateRange(5, 300)]
    [int]$OcrTimeoutSeconds = 45,

    [ValidateRange(1, 100000)]
    [int]$Page = 1,

    [string]$Box = '',
    [switch]$RotateProbe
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

if ($Action -eq 'Prepare') {
    if (-not $PdfPath -and -not $TranscriptPath) {
        throw 'Either -PdfPath or -TranscriptPath must be provided for -Action Prepare.'
    }
    $exeArgs = @(
        '--mode', 'prepare',
        "--work-dir=$WorkDir",
        "--dpi=$Dpi",
        "--preview-max-px=$PreviewMaxPx",
        "--ocr-timeout=$OcrTimeoutSeconds"
    )
    if ($Pages -and $Pages.Trim()) {
        $exeArgs += "--pages=$Pages"
    }
    if ($ForceOcr) {
        $exeArgs += '--force-ocr'
    }
    if ($PdfPath -and $PdfPath.Trim()) {
        $exeArgs += '--print-resolved'
        $exeArgs += @('--', $PdfPath)
    } else {
        $exeArgs += "--transcript=$TranscriptPath"
    }
    Invoke-PdfTranslatorExe -Arguments $exeArgs
} else {
    if (-not $Box -or -not $Box.Trim()) {
        throw '-Box (x1,y1,x2,y2) is required for -Action OcrRegion.'
    }
    $exeArgs = @(
        '--mode', 'ocr-region',
        "--work-dir=$WorkDir",
        "--page=$Page",
        "--box=$Box",
        "--ocr-timeout=$OcrTimeoutSeconds"
    )
    if ($RotateProbe) {
        $exeArgs += '--rotate-probe'
    }
    Invoke-PdfTranslatorExe -Arguments $exeArgs
}
