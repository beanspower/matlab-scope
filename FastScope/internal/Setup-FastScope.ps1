#requires -Version 5.1
[CmdletBinding()] param([string]$MatlabRoot,[string]$Cache=$env:FASTSCOPE_CACHE,[switch]$CacheOnly,[string]$WorkDirectory=$env:FASTSCOPE_WORK)
$ErrorActionPreference='Stop'
# Classify before using an installed interpreter. Refuse modified bootstrap files rather than executing them.
function Get-LaunchPlan([string]$Media,[string]$Local) {
    $offline=Test-Path -LiteralPath (Join-Path $Media 'template/payload/viewer/runtime')
    $rt=if($offline){Join-Path $Media 'template/payload/viewer/runtime'}else{Join-Path $Local 'viewer/runtime'}
    if((-not $offline) -and (-not (Test-Path -LiteralPath $rt))){return 'materialize'}
    $pins=@{
        'python.exe'='4d6f5f81a4bca11191c4c7c6b43632694d0a4ce74e068619d8fdc161d469859a'
        'python312.dll'='9a0e3435aaa680d868150f87ab3e388ad2eebc22f87e036155c7b4eda8cd2120'
        'python3.dll'='fb975a606e7fbf74f64260e3f60c3490b4f74a183c0926fd6ed1ac4c52ac7b1c'
        'python312.zip'='fb131c0ef7e35cc5250a74c8cd18744bf4115fb8163710711f3758d7df3d1f88'
        'python312._pth'='cbe7b6362a4981f6e5ff3685a7746274adb3eefe1998176d45bbeb42d695652d'
        'vcruntime140.dll'='052ad6a20d375957e82aa6a3c441ea548d89be0981516ca7eb306e063d5027f4'
        'vcruntime140_1.dll'='6a99bc0128e0c7d6cbbf615fcc26909565e17d4ca3451b97f8987f9c6acbc6c8'
    }
    Write-Host 'Checking pinned Python startup files...'
    $missing=$false
    foreach($n in $pins.Keys){
        $f=Join-Path $rt $n
        if(-not [IO.File]::Exists($f)){$missing=$true;continue}
        if((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash -ne $pins[$n]){throw "Changed runtime, not used or overwritten: $f"}
    }
    if($missing){if($offline){throw 'Incomplete offline media; extract the entire archive again.'};return 'materialize'}
    if($offline){return 'offline'};return 'installed'
}
function Invoke-FSVerifiedPython([string]$Runtime,[string[]]$PyArgs) {
    # Do not execute local .pth / sitecustomize or load a DLL from an incomplete installation.
    $pins=Join-Path $PSScriptRoot 'template/bootstrap23.json'
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $pins).Hash -ne '61746c65d84dfff42fd06d4996f1f171b4059a44c620a3c958f8f5d050a32a9f'){throw 'Invalid bootstrap manifest'}
    $data=Get-Content -Raw -LiteralPath $pins | ConvertFrom-Json
    $dir=Join-Path ([IO.Path]::GetTempPath()) ('FastScopeBootstrap_'+[Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($dir)
    try {
        $count=0;$total=@($data.PSObject.Properties).Count
        Write-Host "Preparing isolated verified installer Python: 0/$total"
        foreach ($item in $data.PSObject.Properties) {
            $f=Join-Path $Runtime $item.Name
            if(-not [IO.File]::Exists($f)){return 78}
            $dest=Join-Path $dir $item.Name
            [IO.File]::Copy($f,$dest,$false)
            if((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ne $item.Value){throw "Modified runtime file: $f"}
            $count++
            if ($count % 5 -eq 0 -or $count -eq $total){Write-Host "Preparing installer Python: $count/$total"}
        }
        [IO.File]::WriteAllLines((Join-Path $dir 'python312._pth'),[string[]]@('python312.zip','.'),[Text.Encoding]::ASCII)
        Write-Host 'Starting verified installer... (progress follows)'
        & (Join-Path $dir 'python.exe') @PyArgs | Out-Host
        return $LASTEXITCODE
    } finally {[IO.Directory]::Delete($dir,$true)}
}
function Invoke-FastScopeSetup {
    if($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem){throw 'Windows x64 required.'}
    if(-not $env:LOCALAPPDATA){throw 'Missing LOCALAPPDATA'}
    $root=Join-Path $env:LOCALAPPDATA 'FastScope/v0.1.1-r2016a'
    foreach($rel in 'FastScope','FastScope/v0.1.1-r2016a','FastScope/v0.1.1-r2016a/viewer','FastScope/v0.1.1-r2016a/viewer/runtime'){
        $item=Join-Path $env:LOCALAPPDATA $rel
        if((Test-Path -LiteralPath $item) -and ((Get-Item -Force -LiteralPath $item).Attributes -band [IO.FileAttributes]::ReparsePoint)){throw "Linked destination not used: $item"}
    }
    Write-Host "Detecting existing FastScope or full offline media..."
    $plan=Get-LaunchPlan $PSScriptRoot $root
    if($plan -ne 'materialize'){
        $rt=if($plan -eq 'offline'){Join-Path $PSScriptRoot 'template/payload/viewer/runtime'}else{Join-Path $root 'viewer/runtime'}
        $arguments=@('-I','-S','-B','-u',(Join-Path $PSScriptRoot 'template/setup23.py'))
        if($plan -eq 'offline'){$arguments+='--full'}
        if($MatlabRoot){$arguments+=@('--matlab-root',$MatlabRoot)}
        Write-Host "FastScope H26: $plan (no download)."
        $rc=Invoke-FSVerifiedPython $rt $arguments
        if($rc -ne 78 -or $plan -eq 'offline'){return $rc}
    }
    $opt=@{Mode='Online'}
    if($MatlabRoot){$opt.MatlabRoot=$MatlabRoot};if($Cache){$opt.Cache=$Cache};if($CacheOnly){$opt.CacheOnly=$true};if($WorkDirectory){$opt.WorkDirectory=$WorkDirectory}
    Write-Host 'FastScope H26: installing / repairing. Verified download cache is reused.'
    & (Join-Path $PSScriptRoot 'Build-FastScope.ps1') @opt | Out-Host
    return $LASTEXITCODE
}
if($MyInvocation.InvocationName -ne '.') {
    Write-Host 'FastScope H26 - automatic R2016a setup'
    $clock=[Diagnostics.Stopwatch]::StartNew()
    try {
        $rc=Invoke-FastScopeSetup
        if($rc -eq 0){Write-Host ("FastScope setup completed successfully ({0:N1}s). See the installation log above." -f $clock.Elapsed.TotalSeconds)}
        else{Write-Host "FastScope setup stopped (exit $rc). See the log above."}
        exit $rc
    }catch{[Console]::Error.WriteLine($_.Exception.Message);exit 1}
}
