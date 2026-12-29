#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Online','Offline','Install','Pack')]
    [string]$Mode,
    [string]$Cache = $env:FASTSCOPE_CACHE,
    [switch]$CacheOnly,
    [string]$WorkDirectory = $env:FASTSCOPE_WORK,
    [string]$OutputDirectory,
    [string]$MatlabRoot
)
# Only this process uses these settings. No Python/pip/VS/pwsh installation is needed.
$ErrorActionPreference='Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'This package targets Windows x64 only.'
}
if ([string]::IsNullOrWhiteSpace($Cache)) {
    if (-not $env:LOCALAPPDATA) {throw 'LOCALAPPDATA is not available.'}
    $Cache=Join-Path $env:LOCALAPPDATA 'FastScope\DownloadCache\R2016a'
}
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {$OutputDirectory=Join-Path $PSScriptRoot 'output'}
if ([string]::IsNullOrWhiteSpace($WorkDirectory)) {$WorkDirectory=$PSScriptRoot}
$WorkDirectory=[IO.Path]::GetFullPath($WorkDirectory)
$Cache=[IO.Path]::GetFullPath($Cache)
$OutputDirectory=[IO.Path]::GetFullPath($OutputDirectory)
$Mode=if ($Mode -in 'Offline','Pack') {'Offline'} else {'Online'}
$src=Join-Path $PSScriptRoot 'template'
$srcPrefix=$src.TrimEnd('\','/')+[IO.Path]::DirectorySeparatorChar
foreach ($p in @($Cache,$OutputDirectory,$WorkDirectory)) {
    if (($p.TrimEnd('\','/')+'\').StartsWith($srcPrefix,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Cache, output and work directories must not be inside template/.'
    }
}
foreach ($rel in @('installer.py','INSTALL_FastScope.bat','OPEN_Viewer.bat','payload\verify_runtime.py','payload\matlab\fastscope_setup_release.m')) {
    if (-not [IO.File]::Exists((Join-Path $src $rel))) {throw "Missing template file: $rel. Extract the entire Lite ZIP first."}
}
# Recursion rejects directory junctions/symlinks to avoid packaging external trees.
function Copy-FSBuildTree([string]$From,[string]$To) {
    $info=[IO.DirectoryInfo]::new($From)
    if ($info.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Linked template folder: $From"}
    [void][IO.Directory]::CreateDirectory($To)
    foreach ($item in $info.GetFileSystemInfos()) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Linked template item: $($item.FullName)"}
        if ($item.Name -in '.git','__pycache__','.venv' -or $item.Extension -ieq '.pyc') {continue}
        $dest=[IO.Path]::Combine($To,$item.Name)
        if ($item -is [IO.DirectoryInfo]) {Copy-FSBuildTree $item.FullName $dest}
        else {[IO.File]::Copy($item.FullName,$dest,$false)}
    }
}
$token=[Guid]::NewGuid().ToString('N')
$work=Join-Path $WorkDirectory ('fs_'+$token.Substring(0,12))
$stage=Join-Path $work 'FastScope_R2016a'
$payload=Join-Path $stage 'payload'
$cacheLock=$null
$part=$null
$exitCode=1
$ownsWork=$false
try {
    if (Test-Path -LiteralPath $work) {throw 'Temporary staging name collision; retry.'}
    [void][IO.Directory]::CreateDirectory($work); $ownsWork=$true
    [void][IO.Directory]::CreateDirectory($Cache)
    try {$cacheLock=[IO.File]::Open((Join-Path $Cache 'build.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)}
    catch {throw "Cannot lock dependency cache; another build may be using it. Cache: $Cache. $($_.Exception.Message)"}
    Write-Host "Dependency cache: $Cache"
    Write-Host "Preparing R2016a package in $work"
    Copy-FSBuildTree $src $stage
    [Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    . (Join-Path $PSScriptRoot 'Build-Viewer.ps1')
    . (Join-Path $PSScriptRoot 'Build-Tdm.ps1')
    Build-FastScopeViewer $Cache $payload -CacheOnly:$CacheOnly
    Build-FastScopeTdm $Cache $payload -CacheOnly:$CacheOnly
    $cacheLock.Dispose(); $cacheLock=$null
    $python=Join-Path $payload 'viewer\runtime\python.exe'
    $gcc=Join-Path $payload 'toolchain\tdm64\bin\gcc.exe'
    foreach ($required in @($python,$gcc)) {
        if (-not [IO.File]::Exists($required)) {throw "Dependency build did not produce $required"}
    }
    # Static release/wheel checks; no MATLAB or GUI needed when packing offline.
    & $python -B (Join-Path $payload 'verify_runtime.py')
    if ($LASTEXITCODE -ne 0) {throw "Viewer runtime verification failed ($LASTEXITCODE)."}
    $version=(& $gcc '-dumpversion' | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $version -ne '4.9.2') {throw "Unexpected GCC version: $version"}
    $target=(& $gcc '-dumpmachine' | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $target -ne 'x86_64-w64-mingw32') {throw "Unexpected GCC target: $target"}
    $banner=(& $gcc '--version' | Out-String)
    if ($LASTEXITCODE -ne 0 -or $banner -notmatch 'tdm') {throw 'Compiler does not identify itself as TDM-GCC.'}
    if ($Mode -eq 'Online') {
        # Online only: never prompt to choose a target. Keep offline installer interactive.
        Push-Location -LiteralPath $stage
        try {
            $installArgs=@('-B',(Join-Path $stage 'installer.py'),'--auto')
            if (-not [string]::IsNullOrWhiteSpace($MatlabRoot)) { $installArgs+=@('--matlab-root',$MatlabRoot) }
            & $python @installArgs
            $exitCode=$LASTEXITCODE
        }
        finally {Pop-Location}
        if ($exitCode -ne 0) {throw "The R2016a installer returned $exitCode. Consult its installation log."}
    } else {
        [void][IO.Directory]::CreateDirectory($OutputDirectory)
        $zip=Join-Path $OutputDirectory ('FastScope_R2016a_Offline_{0}_{1}.zip' -f (Get-Date -Format 'yyyyMMdd_HHmmss'),$token.Substring(0,6))
        $part=$zip+'.partial'
        # Run the already verified embedded Python; no system Python or PowerShell ZIP limits.
        $packer=Join-Path $work 'make_zip.py'
        $program=@'
import os, sys, zipfile
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
with zipfile.ZipFile(dst, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as z:
    for base, dirs, files in os.walk(src):
        dirs.sort()
        for name in sorted(files):
            p = Path(base) / name
            if p.is_symlink() or p.is_junction():
                raise RuntimeError("Unexpected linked item: " + str(p))
            z.write(p, p.relative_to(src).as_posix())
with zipfile.ZipFile(dst, "r") as z:
    required = {"installer.py","INSTALL_FastScope.bat","OPEN_Viewer.bat","payload/toolchain/tdm64/bin/gcc.exe","payload/viewer/runtime/python.exe","payload/matlab/fastscope_setup_release.m"}
    if not required.issubset(z.namelist()): raise RuntimeError("Incomplete offline ZIP")
    bad = z.testzip()
    if bad is not None: raise RuntimeError("Corrupt ZIP member: " + bad)
'@
        [IO.File]::WriteAllText($packer,$program,[Text.UTF8Encoding]::new($false))
        Write-Host 'Creating and reading back the offline ZIP (this may take several minutes)...'
        & $python -B $packer $stage $part
        if ($LASTEXITCODE -ne 0) {throw "ZIP build/validation failed ($LASTEXITCODE)."}
        [IO.File]::Move($part,$zip); $part=$null
        Write-Host "Offline package: $zip"
        Write-Host ('SHA256: '+(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash)
        Write-Host 'On the target PC, extract the full ZIP and run INSTALL_FastScope.bat.'
        $exitCode=0
    }
} catch {
    [Console]::Error.WriteLine("FastScope: "+$_.Exception.Message)
    if ($exitCode -eq 0) {$exitCode=1}
} finally {
    if ($null -ne $cacheLock) {$cacheLock.Dispose()}
    if ($part -and [IO.File]::Exists($part)) {try {[IO.File]::Delete($part)} catch {Write-Warning "Partial archive: $part"}}
    if ($ownsWork -and [IO.Directory]::Exists($work)) {
        try {[IO.Directory]::Delete($work,$true)} catch {Write-Warning "Temporary files remain at $work"}
    }
}
exit $exitCode
