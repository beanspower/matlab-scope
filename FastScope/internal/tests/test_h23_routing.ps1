param([Parameter(Mandatory=$true)][string]$StockRuntime)
$ErrorActionPreference='Stop'
$internal=Split-Path $PSScriptRoot -Parent
. (Join-Path $internal 'Setup-FastScope.ps1')
$td=Join-Path ([IO.Path]::GetTempPath()) ('H23 入口 '+[Guid]::NewGuid().ToString('N'))
$media=Join-Path $td 'source path';$local=Join-Path $td '旧安装';
function expect($actual,$wanted){if ($actual -ne $wanted){throw "Expected $wanted, got $actual"}}
try {
 $rt=Join-Path $local 'viewer/runtime';[void][IO.Directory]::CreateDirectory($media)
 expect (Get-LaunchPlan $media $local) materialize
 [void][IO.Directory]::CreateDirectory($rt);[IO.File]::WriteAllText((Join-Path $rt 'incomplete.txt'),'x')
 expect (Get-LaunchPlan $media $local) materialize
 foreach($file in 'python.exe','python312.dll','python312.zip','python3.dll','python312._pth','vcruntime140.dll','vcruntime140_1.dll'){
  [IO.File]::Copy((Join-Path $StockRuntime $file),(Join-Path $rt $file))
 }
 expect (Get-LaunchPlan $media $local) installed
 $parent=Join-Path $media 'template/payload/viewer';[void][IO.Directory]::CreateDirectory($parent)
 Copy-Item -LiteralPath $rt -Destination (Join-Path $parent 'runtime') -Recurse
 expect (Get-LaunchPlan $media $local) offline
 [IO.File]::WriteAllText((Join-Path $parent 'runtime/python.exe'),'modified')
 $blocked=$false;try{Get-LaunchPlan $media $local}catch{$blocked=$true};expect $blocked $true
 'H23 PowerShell routing PASS (fresh, incomplete, installed, full offline, changed bootstrap).'
} finally {if([IO.Directory]::Exists($td)){[IO.Directory]::Delete($td,$true)}}
