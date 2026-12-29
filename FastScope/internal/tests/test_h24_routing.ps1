param([Parameter(Mandatory=$true)][string]$StockRuntime)
$ErrorActionPreference='Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'Setup-FastScope.ps1')
$td=Join-Path ([IO.Path]::GetTempPath()) ('H24 route '+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($td)
$originalOS=$env:OS;$originalLocal=$env:LOCALAPPDATA
function expect($actual,$wanted){if ($actual -ne $wanted){throw "Expected $wanted, got $actual"}}
try {
 $env:OS='Windows_NT';$env:LOCALAPPDATA=$td
 # Fixture uses the original pinned bootstrap PE files. No Windows executables run here.
 $local=Join-Path $td 'FastScope/v0.1.1-r2016a';$rt=Join-Path $local 'viewer/runtime'
 [void][IO.Directory]::CreateDirectory($rt)
 foreach($f in @('python.exe','python312.dll','python312.zip','python3.dll','python312._pth','vcruntime140.dll','vcruntime140_1.dll')) {
   [IO.File]::Copy((Join-Path $StockRuntime $f),(Join-Path $rt $f))
 }
 expect (Get-LaunchPlan $td $local) 'installed'
 # Execute actual PowerShell routing functions; platform installer mocked explicitly.
 function Invoke-FSVerifiedPython([string]$Runtime,[string[]]$PyArgs) {
   if($PyArgs -notcontains '-u'){throw 'Missing unbuffered flag'}
   if(-not ($PyArgs[-1].EndsWith('MATLAB path'))){throw 'Lost explicit path'}
   return 0
 }
 $MatlabRoot='R2016a MATLAB path'
 expect (Invoke-FastScopeSetup) 0
 function Invoke-FSVerifiedPython([string]$Runtime,[string[]]$PyArgs) {return 5}
 expect (Invoke-FastScopeSetup) 5
 'H24 PowerShell installed success/error return PASS (mock platform boundary)'
} finally {
 $env:OS=$originalOS;$env:LOCALAPPDATA=$originalLocal
 [IO.Directory]::Delete($td,$true)
}
# Fresh/cache-backed online path executes the launcher in a new PowerShell process.
$mock=Join-Path ([IO.Path]::GetTempPath()) ('FS24 online path '+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($mock)
try {
 Copy-Item -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'Setup-FastScope.ps1') -Destination $mock
 @'
param([string]$Mode,[switch]$CacheOnly,[string]$MatlabRoot,[string]$Cache,[string]$WorkDirectory)
if($Mode -ne 'Online' -or !$CacheOnly -or $MatlabRoot -ne 'C:\MATLAB Space\16a' -or !$Cache){exit 6}
Write-Host 'MOCK cache/online build called'
exit ([int]$env:FS24_MOCK_RC)
'@ | Set-Content -LiteralPath (Join-Path $mock 'Build-FastScope.ps1') -Encoding ascii
 $env:OS='Windows_NT';$env:LOCALAPPDATA=Join-Path $mock 'local'
 $proc=(Get-Process -Id $PID).Path
 foreach($rc in 0,11){
  $env:FS24_MOCK_RC=[string]$rc
  & $proc -NoProfile -File (Join-Path $mock 'Setup-FastScope.ps1') -MatlabRoot 'C:\MATLAB Space\16a' -CacheOnly -Cache (Join-Path $mock 'cache')
  expect $LASTEXITCODE $rc
 }
 'H24 PowerShell fresh online success/error return PASS (mock platform boundary)'
} finally {
 $env:OS=$originalOS;$env:LOCALAPPDATA=$originalLocal;Remove-Item Env:FS24_MOCK_RC -ErrorAction SilentlyContinue
 [IO.Directory]::Delete($mock,$true)
}
