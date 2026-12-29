. (Join-Path $PSScriptRoot 'Build-Download.ps1')
# FastScope R2016a viewer dependency builder, Windows PowerShell 5.1 / PowerShell 7.
# Input archives are unmodified x64 upstream releases. Only the embedded ._pth is customized.
# Dot-source this file. It installs nothing globally, does not use pip and never modifies PATH.
function Get-FastScopeViewerInputs {
    @(
        @{ File='python-3.12.10-embed-amd64.zip'; SHA='4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'; URL='https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' }
        @{ File='numpy-2.2.6-cp312-cp312-win_amd64.whl'; SHA='c1f9540be57940698ed329904db803cf7a402f3fc200bfe599334c9bd84a40b2'; URL='https://files.pythonhosted.org/packages/36/fa/8c9210162ca1b88529ab76b41ba02d433fd54fecaf6feb70ef9f124683f1/numpy-2.2.6-cp312-cp312-win_amd64.whl' }
        @{ File='pyside6_essentials-6.9.3-cp39-abi3-win_amd64.whl'; SHA='21f98077c135864473089e59a6a0bd828e64c6644b3dd7267b102da4a2ee8f21'; URL='https://files.pythonhosted.org/packages/a0/52/b558c79bc32310361a37d1e894c2251a3557daec380be5f6d2a9223e8ef3/pyside6_essentials-6.9.3-cp39-abi3-win_amd64.whl' }
        @{ File='shiboken6-6.9.3-cp39-abi3-win_amd64.whl'; SHA='f1498176d2d5bcade7d662e1fc5143980fb008b6c78b966289d29a4ae86cd0c6'; URL='https://files.pythonhosted.org/packages/50/be/f6bb3fc89623dd01ac67cd6be357e585ea5081536b275008b6c8d6fa7c28/shiboken6-6.9.3-cp39-abi3-win_amd64.whl' }
        @{ File='pyqtgraph-0.13.7-py3-none-any.whl'; SHA='7754edbefb6c367fa0dfb176e2d0610da3ada20aa7a5318516c74af5fb72bf7a'; URL='https://files.pythonhosted.org/packages/7b/34/5702b3b7cafe99be1d94b42f100e8cc5e6957b761fcb1cf5f72d492851da/pyqtgraph-0.13.7-py3-none-any.whl' }
    )
}

function Get-FastScopeViewerArchive {
    param([Parameter(Mandatory)] [string] $Cache,
          [Parameter(Mandatory)] [hashtable] $Spec,
          [switch] $CacheOnly)
    Get-FastScopePinnedArchive -Cache $Cache -File $Spec.File -SHA $Spec.SHA -URL $Spec.URL -CacheOnly:$CacheOnly
}

function Expand-FastScopeViewerArchives {
    param([Parameter(Mandatory)] [string[]] $Files,
          [Parameter(Mandatory)] [string] $Destination)
    $ErrorActionPreference = 'Stop'
    if ($Files.Count -ne 5 -or (Test-Path -LiteralPath $Destination)) {
        throw 'Need five verified archives and a fresh staging directory.'
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($files[0],$Destination)
    $site = Join-Path $Destination 'Lib/site-packages'
    [void][IO.Directory]::CreateDirectory($site)
    # Extract with .NET (including files beginning with "."), exactly as in the reference verifier.
    for ($i=1; $i -lt $files.Count; $i++) {
        [IO.Compression.ZipFile]::ExtractToDirectory($files[$i],$site)
    }
    $pth = "python312.zip`n.`nLib/site-packages`n..`nimport site`n"
    [IO.File]::WriteAllText((Join-Path $Destination 'python312._pth'),$pth,[Text.Encoding]::ASCII)

}

function Build-FastScopeViewer {
    [CmdletBinding()]
    param([Parameter(Mandatory,Position=0)] [string] $Cache,
          [Parameter(Mandatory,Position=1)] [string] $Payload,
          [switch] $CacheOnly)
    $ErrorActionPreference = 'Stop'
    $Cache = [IO.Path]::GetFullPath($Cache)
    $Payload = [IO.Path]::GetFullPath($Payload)
    [void][IO.Directory]::CreateDirectory($Cache)
    $viewer = Join-Path $Payload 'viewer'
    $runtime = Join-Path $viewer 'runtime'
    $verify = Join-Path $Payload 'verify_runtime.py'
    if (-not (Test-Path -LiteralPath $verify -PathType Leaf)) { throw "Incomplete FastScope template: $verify" }
    if (-not (Test-Path -LiteralPath (Join-Path $viewer 'fastscope/gui.py') -PathType Leaf)) {
        throw "Incomplete FastScope template: viewer/fastscope/gui.py"
    }
    if (Test-Path -LiteralPath $runtime) { throw "Refusing to overwrite an existing runtime: $runtime. Use a fresh staging directory." }

    $items = @(Get-FastScopeViewerInputs)
    $files = @(foreach ($spec in $items) {
        Get-FastScopeViewerArchive -Cache $Cache -Spec $spec -CacheOnly:$CacheOnly
    })
    $temp = Join-Path $viewer ('.rt-' + [guid]::NewGuid().ToString('N').Substring(0,8))
    $committed = $false
    try {
        Write-Host '[build] Unpacking CPython and four pinned wheels...'
        Expand-FastScopeViewerArchives -Files $files -Destination $temp
        [IO.Directory]::Move($temp,$runtime)
        $committed = $true
        $py = Join-Path $runtime 'python.exe'
        Write-Host '[verify] Checking pinned CPython files and every wheel RECORD...'
        & $py -B $verify
        if ($LASTEXITCODE -ne 0) { throw "Viewer runtime verification failed (exit $LASTEXITCODE)." }
        $committed = $false
        Write-Host '[ok] Embedded Viewer is ready.'
    } finally {
        # Only remove staging directories made by this invocation.
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force -Recurse }
        if ($committed -and (Test-Path -LiteralPath $runtime)) { Remove-Item -LiteralPath $runtime -Force -Recurse }
    }
}
