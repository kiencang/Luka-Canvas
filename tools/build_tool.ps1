<#
.SYNOPSIS
    Builds tools\pdf_translator\pdf_translator.exe from tools\src\cli.py via PyInstaller (CI & dev tool).
.DESCRIPTION
    Single-source build script used locally by developers and on GitHub Actions (windows-latest).
    Not called during normal PDF translation workflows. Compatible with Windows PowerShell 5.1 and PowerShell 7+.
#>
param(
    [string]$OutDir = '',
    [string]$PythonExe = 'python'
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

$srcScript = Join-Path $PSScriptRoot 'src\cli.py'
if (-not (Test-Path -LiteralPath $srcScript -PathType Leaf)) {
    throw "Build source not found: $srcScript"
}
$absSrc = (Resolve-Path -LiteralPath $srcScript).Path

$rawOutDir = if ($OutDir -and $OutDir.Trim()) { $OutDir } else { Join-Path $PSScriptRoot 'pdf_translator' }
$absOutDir = Resolve-SafeOutDirectory -OutDir $rawOutDir -ParamName '-OutDir'

$tempBase = if ($env:TEMP -and $env:TEMP.Trim()) { $env:TEMP } else { [System.IO.Path]::GetTempPath() }
$stageRoot = Join-Path $tempBase ("luka_canvas_pyi_" + [Guid]::NewGuid().ToString("N"))
Assert-SafeOutputPath -TargetPath $stageRoot -Label 'TempBuildRoot' -IsDirectory
[void][System.IO.Directory]::CreateDirectory($stageRoot)

$prevUtf8 = $env:PYTHONUTF8
$prevNoPyc = $env:PYTHONDONTWRITEBYTECODE
try {
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'

    & $PythonExe -m PyInstaller --version | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller not available under '$PythonExe'. Install build deps via: pip install -r tools\src\requirements-build.txt"
    }

    $distDir = Join-Path $stageRoot 'dist'
    $workDir = Join-Path $stageRoot 'work'
    $specDir = Join-Path $stageRoot 'spec'
    $excludes = @(
        'tkinter', 'matplotlib', 'scipy', 'pandas', 'cv2', 'unittest',
        'fontTools', 'lxml', 'setuptools', 'pkg_resources', 'pytest', 'ssl', 'xml'
    )
    $srcDir = Join-Path $PSScriptRoot 'src'
    $pyiArgs = @(
        '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onedir',
        '--name', 'pdf_translator',
        '--paths', $srcDir,
        '--hidden-import', 'pymupdf',
        '--hidden-import', 'PIL',
        '--hidden-import', 'numpy',
        '--distpath', $distDir,
        '--workpath', $workDir,
        '--specpath', $specDir
    )
    foreach ($mod in $excludes) {
        $pyiArgs += @('--exclude-module', $mod)
    }
    $pyiArgs += $absSrc

    Write-Output "Building pdf_translator.exe from $absSrc..."
    & $PythonExe @pyiArgs
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }

    $builtDir = Join-Path $distDir 'pdf_translator'
    $builtExe = Join-Path $builtDir 'pdf_translator.exe'
    if (-not (Test-Path -LiteralPath $builtExe -PathType Leaf)) {
        throw "PyInstaller build did not produce expected executable: $builtExe"
    }

    & $builtExe --help | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Smoke check (--help) failed on built executable: $builtExe"
    }

    if (Test-Path -LiteralPath $absOutDir) {
        Remove-Item -LiteralPath $absOutDir -Recurse -Force
    }
    $parentOut = Split-Path $absOutDir -Parent
    if ($parentOut -and -not (Test-Path -LiteralPath $parentOut -PathType Container)) {
        [void][System.IO.Directory]::CreateDirectory($parentOut)
    }
    Copy-Item -LiteralPath $builtDir -Destination $absOutDir -Recurse -Force

    $stats = Get-ChildItem -LiteralPath $absOutDir -Recurse -File | Measure-Object -Property Length -Sum
    Write-Output ("Built pdf_translator -> {0} ({1} files, {2:N1} MB)" -f $absOutDir, $stats.Count, ($stats.Sum / 1MB))
} finally {
    if ($null -eq $prevUtf8) { Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue } else { $env:PYTHONUTF8 = $prevUtf8 }
    if ($null -eq $prevNoPyc) { Remove-Item Env:PYTHONDONTWRITEBYTECODE -ErrorAction SilentlyContinue } else { $env:PYTHONDONTWRITEBYTECODE = $prevNoPyc }
    Remove-Item -LiteralPath $stageRoot -Recurse -Force -ErrorAction SilentlyContinue
}
