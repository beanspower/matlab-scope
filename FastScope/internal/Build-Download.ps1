# Network change only. The digest and upstream URL are supplied by the pinned H10 manifests.
function Get-FastScopeSources([string]$URL) {
    $up = [uri]$URL
    if (-not $up.IsAbsoluteUri -or $up.Scheme -ne 'https') { throw "Expected HTTPS upstream: $URL" }
    switch ($up.Host) {
        'files.pythonhosted.org' {
            if ($up.AbsolutePath.StartsWith('/packages/')) {
                'https://mirrors.tuna.tsinghua.edu.cn/pypi/web' + $up.AbsolutePath
            }
        }
        'www.python.org' {
            if ($up.AbsolutePath.StartsWith('/ftp/python/')) {
                'https://mirrors.huaweicloud.com/python/' + $up.AbsolutePath.Substring('/ftp/python/'.Length)
            }
        }
        'downloads.sourceforge.net' {
            foreach ($node in @('netix','pilotfiber','phoenixnap')) {
                "https://$node.dl.sourceforge.net" + $up.AbsolutePath
            }
        }
    }
    $URL
}

function Receive-FastScopeFile([string]$Source,[string]$Destination) {
    # Use the original Windows PowerShell network stack / system proxy; no global changes.
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -UseBasicParsing -Uri $Source -OutFile $Destination -TimeoutSec 180 -MaximumRedirection 8 -ErrorAction Stop
}

function Format-FastScopeManualDownload {
    param([string]$File,[string]$Target,[string]$SHA,[string[]]$Sources,[string[]]$Failures,[switch]$CacheOnly)
    $lines = @()
    if ($CacheOnly) { $lines += '[CacheOnly] 未联网，缓存缺失或校验不符。' }
    else { $lines += '所有下载地址都未能取得校验正确的文件。' }
    $lines += '【手动补文件】只需下载下面这一个文件，不用重下已通过校验的依赖。'
    $lines += "文件名：$File"
    $lines += "保存到（含文件名）：$Target"
    $lines += "预期 SHA-256：$SHA"
    for ($j=0; $j -lt $Sources.Count; $j++) {
        $label = if ($j -eq 0) { '首选下载地址' } else { "备用下载地址 $j" }
        $lines += ("{0}：{1}" -f $label,$Sources[$j])
    }
    $lines += '按原名保存，不要解压、改后缀或跳过校验。若目标处已有错误文件，先移到别处保留，再放入下载好的文件。'
    if ($File -eq 'tdm64-gcc-4.9.2.exe') { $lines += '不要双击或运行这个 TDM-GCC 安装程序；FastScope 会校验并自行提取。' }
    $lines += '完成后重新双击 INSTALL_Online.bat；若原本在生成离线包，重新运行 BUILD_Offline.bat。自定义缓存路径请沿用原 -Cache 参数。'
    if ($Failures.Count) { $lines += '本次尝试结果（对应以上地址顺序）：'; $lines += $Failures }
    return ($lines -join [Environment]::NewLine)
}

function Get-FastScopePinnedArchive {
    param([Parameter(Mandatory)][string]$Cache,[Parameter(Mandatory)][string]$File,
          [Parameter(Mandatory)][string]$SHA,[Parameter(Mandatory)][string]$URL,[switch]$CacheOnly)
    $ErrorActionPreference = 'Stop'
    $target = [IO.Path]::GetFullPath((Join-Path $Cache $File))
    if ([IO.File]::Exists($target)) {
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash -ieq $SHA) {
            Write-Host "[cache OK] $File"
            return $target
        }
        Write-Warning "Invalid cached SHA-256: $target. Will preserve this file; it will NOT be used."
    }
    $sources = @(Get-FastScopeSources $URL)
    if ($CacheOnly) { throw (Format-FastScopeManualDownload -File $File -Target $target -SHA $SHA -Sources $sources -CacheOnly) }
    $errorsFound = @()
    $protocol = [Net.ServicePointManager]::SecurityProtocol
    try {
        [Net.ServicePointManager]::SecurityProtocol = $protocol -bor [Net.SecurityProtocolType]::Tls12
        for ($i=0; $i -lt $sources.Count; $i++) {
            $source = $sources[$i]
            $part = $target + '.part-' + [guid]::NewGuid().ToString('N')
            try {
                try {
                    Write-Host ("[download {0}/{1}] {2} <- {3}" -f ($i+1),$sources.Count,$File,$source)
                    $reason = 'Network/HTTP error or timeout.'
                    Receive-FastScopeFile $source $part
                    $reason = 'Cannot read the received file.'
                    $stream = [IO.File]::OpenRead($part)
                    try { $first=$stream.ReadByte(); $second=$stream.ReadByte() } finally { $stream.Dispose() }
                    $expectExe = $File.EndsWith('.exe',[StringComparison]::OrdinalIgnoreCase)
                    if (($expectExe -and ($first -ne 77 -or $second -ne 90)) -or
                        (-not $expectExe -and ($first -ne 80 -or $second -ne 75))) {
                        $reason = 'Not the expected binary archive (empty, HTML, or damaged response).'
                        throw $reason
                    }
                    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $part).Hash
                    if ($actual -ine $SHA) { $reason = "SHA-256 mismatch (got $actual)."; throw $reason }
                } catch {
                    # Only local categories and digests enter logs; do not echo HTTP bodies or private proxy configuration.
                    $errorsFound += ('[{0}] {1}' -f ($i+1),$reason)
                    Write-Warning ("[rejected {0}/{1}] {2}: {3}" -f ($i+1),$sources.Count,$File,$reason)
                    continue
                }
                # Outer build holds the cache lock. Never publish or remove an unverified
                # download. Preserve an existing bad file only AFTER a good source succeeds.
                if ([IO.File]::Exists($target)) {
                    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash -ieq $SHA) { return $target }
                    $held = $target + '.bad-' + [guid]::NewGuid().ToString('N')
                    [IO.File]::Move($target,$held)
                    Write-Warning "Previous invalid cached file preserved as $held"
                }
                [IO.File]::Move($part,$target)
                Write-Host "[verified] $File"
                return $target
            } finally { if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) } }
        }
        throw (Format-FastScopeManualDownload -File $File -Target $target -SHA $SHA -Sources $sources -Failures $errorsFound)
    } finally { [Net.ServicePointManager]::SecurityProtocol = $protocol }
}
