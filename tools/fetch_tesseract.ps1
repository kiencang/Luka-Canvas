<#
.SYNOPSIS
    Downloads, SHA-256 verifies, unpacks, and DLL-prunes portable Tesseract 5.4.0 + eng.traineddata (dev/CI script).
.DESCRIPTION
    Fetches the pinned UB-Mannheim Windows x64 Tesseract installer and tesseract-ocr/tessdata_best eng.traineddata,
    verifies both SHA-256 hashes, extracts with 7z, and keeps only tesseract.exe + DLLs actually imported by
    tesseract.exe (pruning unused training/GUI DLLs) plus tessdata\eng.traineddata.
#>
param(
    [string]$OutDir = '',
    [string]$PythonExe = 'python'
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$pathGuardsScript = Join-Path $PSScriptRoot '_path_guards.ps1'
. $pathGuardsScript

$TESS_URL = 'https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe'
$TESS_SHA256 = 'C885FFF6998E0608BA4BB8AB51436E1C6775C2BAFC2559A19B423E18678B60C9'

$ENG_URL = 'https://github.com/tesseract-ocr/tessdata_best/raw/4.1.0/eng.traineddata'
$ENG_SHA256 = '8280AED0782FE27257A68EA10FE7EF324CA0F8D85BD2FD145D1C2B560BCB66BA'

$rawOutDir = if ($OutDir -and $OutDir.Trim()) { $OutDir } else { Join-Path $PSScriptRoot 'bin\tesseract' }
$absOutDir = Resolve-SafeOutDirectory -OutDir $rawOutDir -ParamName '-OutDir' -Create
$tessDataDir = Join-Path $absOutDir 'tessdata'
[void][System.IO.Directory]::CreateDirectory($tessDataDir)

$tempBase = if ($env:TEMP -and $env:TEMP.Trim()) { $env:TEMP } else { [System.IO.Path]::GetTempPath() }
$stage = Join-Path $tempBase ("luka_tess_fetch_" + [Guid]::NewGuid().ToString("N"))
Assert-SafeOutputPath -TargetPath $stage -Label 'TempStage' -IsDirectory
[void][System.IO.Directory]::CreateDirectory($stage)

try {
    # Locate 7z (preinstalled on GitHub Actions windows-latest; fallback downloads standalone 7z locally)
    $sevenZCmd = Get-Command 7z -ErrorAction SilentlyContinue
    if ($sevenZCmd) {
        $sevenZ = $sevenZCmd.Source
    } elseif (Test-Path 'C:\Program Files\7-Zip\7z.exe') {
        $sevenZ = 'C:\Program Files\7-Zip\7z.exe'
    } else {
        Write-Output '7z not found on PATH; downloading standalone 7-Zip extractor into temp...'
        $sevenZr = Join-Path $stage '7zr.exe'
        $sevenPkg = Join-Path $stage '7z2606-x64.exe'
        $sevenDir = Join-Path $stage '7z_tool'
        curl.exe -sSL --fail -o $sevenZr 'https://github.com/ip7z/7zip/releases/download/26.06/7zr.exe'
        curl.exe -sSL --fail -o $sevenPkg 'https://github.com/ip7z/7zip/releases/download/26.06/7z2606-x64.exe'
        [void][System.IO.Directory]::CreateDirectory($sevenDir)
        & $sevenZr x -y "-o$sevenDir" $sevenPkg | Out-Null
        $sevenZ = Join-Path $sevenDir '7z.exe'
    }

    $installer = Join-Path $stage 'tesseract-setup.exe'
    Write-Output "Downloading UB-Mannheim Tesseract 5.4.0..."
    curl.exe -sSL --fail -o $installer $TESS_URL
    $actualTessHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $installer).Hash
    if ($actualTessHash -ne $TESS_SHA256) {
        throw "SHA-256 mismatch for Tesseract installer! Expected $TESS_SHA256, got $actualTessHash"
    }

    $rawExtract = Join-Path $stage 'raw'
    [void][System.IO.Directory]::CreateDirectory($rawExtract)
    & $sevenZ x -y "-o$rawExtract" $installer | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "7z failed to extract Tesseract installer (exit=$LASTEXITCODE)"
    }

    # Copy tesseract.exe and only the DLLs transitively imported by tesseract.exe (PE import BFS)
    $pruneScript = @'
import shutil, struct, sys
from pathlib import Path

raw_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])

def pe_imports(pe_path: Path) -> set[str]:
    data = pe_path.read_bytes()
    if data[:2] != b"MZ":
        return set()
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off:pe_off+4] != b"PE\0\0":
        return set()
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (112 if magic == 0x20B else 96)
    imp_rva, _ = struct.unpack_from("<II", data, dd_off + 8)
    if not imp_rva:
        return set()
    sec_off = opt_off + opt_sz
    secs = []
    for i in range(num_sec):
        s = sec_off + i * 40
        vsz, vrva, rsz, rptr = struct.unpack_from("<IIII", data, s + 8)
        secs.append((vrva, max(vsz, rsz), rptr))
    def rva_to_off(rva):
        for vrva, sz, rptr in secs:
            if vrva <= rva < vrva + sz:
                return rptr + (rva - vrva)
        return None
    off = rva_to_off(imp_rva)
    if off is None:
        return set()
    names = set()
    while True:
        orig_thunk, _, _, name_rva, thunk = struct.unpack_from("<IIIII", data, off)
        if not (orig_thunk or name_rva or thunk):
            break
        noff = rva_to_off(name_rva)
        if noff is not None:
            end = data.index(b"\0", noff)
            names.add(data[noff:end].decode("ascii", errors="ignore").lower())
        off += 20
    return names

avail = {p.name.lower(): p for p in raw_dir.glob("*.dll")}
needed = set()
queue = [raw_dir / "tesseract.exe"]
visited = set()
while queue:
    cur = queue.pop()
    if cur in visited:
        continue
    visited.add(cur)
    for dll in pe_imports(cur):
        if dll in avail and dll not in needed:
            needed.add(dll)
            queue.append(avail[dll])

for old in out_dir.glob("*.dll"):
    old.unlink()
shutil.copy2(raw_dir / "tesseract.exe", out_dir / "tesseract.exe")
for d in sorted(needed):
    shutil.copy2(avail[d], out_dir / avail[d].name)
print(f"Copied tesseract.exe + {len(needed)}/{len(avail)} required DLLs -> {out_dir}")
'@
    $pruneScript | & $PythonExe -X utf8 - $rawExtract $absOutDir
    if ($LASTEXITCODE -ne 0) {
        throw "DLL pruning failed with exit code $LASTEXITCODE"
    }
    if (Test-Path (Join-Path $rawExtract 'doc\LICENSE')) {
        Copy-Item -LiteralPath (Join-Path $rawExtract 'doc\LICENSE') -Destination (Join-Path $absOutDir 'LICENSE.txt') -Force
    }

    $engFile = Join-Path $tessDataDir 'eng.traineddata'
    Write-Output "Downloading tessdata_best/4.1.0/eng.traineddata..."
    curl.exe -sSL --fail -o $engFile $ENG_URL
    $actualEngHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $engFile).Hash
    if ($actualEngHash -ne $ENG_SHA256) {
        throw "SHA-256 mismatch for eng.traineddata! Expected $ENG_SHA256, got $actualEngHash"
    }

    # Smoke test portable tesseract
    $env:TESSDATA_PREFIX = $tessDataDir
    & (Join-Path $absOutDir 'tesseract.exe') --version | Select-Object -First 2
    if ($LASTEXITCODE -ne 0) {
        throw "Portable tesseract.exe smoke test failed (exit=$LASTEXITCODE)"
    }
    $stats = Get-ChildItem -LiteralPath $absOutDir -Recurse -File | Measure-Object -Property Length -Sum
    Write-Output ("Ready portable Tesseract -> {0} ({1} files, {2:N1} MB uncompressed)" -f $absOutDir, $stats.Count, ($stats.Sum / 1MB))
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
}
