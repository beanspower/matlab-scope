. (Join-Path $PSScriptRoot 'Build-Download.ps1')
# Dot-source in Windows PowerShell 5.1+. Run after the pinned viewer runtime stage.
$script:FastScopeTdmHelper = Join-Path $PSScriptRoot 'extract_tdm492.py'
function Build-FastScopeTdm {
    param([Parameter(Mandatory=$true)][string]$Cache,
          [Parameter(Mandatory=$true)][string]$Payload,
          [switch]$CacheOnly)
    $ErrorActionPreference = 'Stop'
    $Cache = [System.IO.Path]::GetFullPath($Cache)
    $Payload = [System.IO.Path]::GetFullPath($Payload)
    [void][System.IO.Directory]::CreateDirectory($Cache)
    $hash = '1726812a66c7198596be65c0c263f9e40cebd33635c98ba3e553f427bfb29bba'
    $url = 'https://downloads.sourceforge.net/project/tdm-gcc/TDM-GCC%20Installer/Previous/1.1309.0/tdm64-gcc-4.9.2.exe'
    $py = Join-Path $Payload 'viewer\runtime\python.exe'
    if (-not [IO.File]::Exists($py)) { throw "Run the embedded Python/viewer build before Build-FastScopeTdm: $py" }
    if (-not [IO.File]::Exists($script:FastScopeTdmHelper)) { throw "Missing extract_tdm492.py beside Build-Tdm.ps1" }
    $archive = Get-FastScopePinnedArchive -Cache $Cache -File 'tdm64-gcc-4.9.2.exe' -SHA $hash -URL $url -CacheOnly:$CacheOnly
    $tool = Join-Path $Payload 'toolchain'
    & $py -I $script:FastScopeTdmHelper $archive $tool
    if ($LASTEXITCODE -ne 0) { throw "Verified TDM component extraction failed (exit $LASTEXITCODE). No compiler was installed globally." }
}
