"""Export one *completed* FastScope v1 recording to a new sibling staging folder.
No index cache, executable, live marker, owner state, or log is copied.
"""
import ctypes
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path, PureWindowsPath


def _path(value):
    p = Path(value).expanduser()
    if '..' in p.parts:
        raise ValueError('不能使用含 .. 的路径')
    return p.absolute()


def _check(p, directory=False):
    s = p.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024:
        raise ValueError('不支持链接或重解析点：' + str(p))
    if directory:
        if not stat.S_ISDIR(s.st_mode):
            raise ValueError('不是文件夹：' + str(p))
    elif not stat.S_ISREG(s.st_mode) or s.st_nlink > 1:
        raise ValueError('非普通单链接文件：' + str(p))
    return s


def _dirs(p):
    for parent in (*reversed(p.parents), p):
        _check(parent, True)


def _sig(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def _publish(src, dst):
    # Windows rename never replaces an existing destination. On Linux use the
    # atomic NOREPLACE operation; ordinary POSIX rename can replace an empty dir.
    if os.name == 'nt':
        os.rename(src, dst)
    elif sys.platform.startswith('linux'):
        func = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
        if func is None:
            raise OSError('系统不支持安全发布新目录')
        if func(-100, os.fsencode(src), -100, os.fsencode(dst), 1):
            n = ctypes.get_errno()
            raise OSError(n, os.strerror(n), str(dst))
    else:
        raise OSError('此平台不支持安全发布新目录')


def _leaf(s):
    # A native R2016a run has flat group*.bin, no subdirectories. Reject
    # path escape, Win32 alternate streams, DOS devices, ambiguous aliases.
    return (isinstance(s, str) and 0 < len(s) <= 255 and
            not re.search(r'[<>:"/\\|?*\x00-\x1f]', s) and
            not s.endswith((' ', '.')) and not PureWindowsPath(s).is_reserved())


def save_record(source_run, destination, progress=None):
    """Return final Path. A nonexisting destination and its existing parent are required.
    Optional callback receives (bytes copied,total); raising cancels without publishing.
    """
    src, dst = _path(source_run), _path(destination)
    if src.name == 'manifest.json' and src.is_file():
        src = src.parent
    _dirs(src); _dirs(dst.parent)
    if not _leaf(dst.name) or dst == src or src in dst.parents:
        raise ValueError('请选择记录外的新文件夹')
    if os.path.lexists(dst):
        raise FileExistsError('目标已存在，不覆盖：' + str(dst))
    def file_entry(name):
        return src / name, _sig(_check(src / name))
    try:
        done = file_entry('done')
    except FileNotFoundError as err:
        raise ValueError('记录尚未正常结束（缺少 done），请停止仿真后再保存') from err
    if done[1][2]:
        raise ValueError('记录结束标志无效')
    mf = file_entry('manifest.json')
    if mf[1][2] > 16*1024*1024:
        raise ValueError('记录清单过大')
    with mf[0].open('rb') as f:
        if _sig(os.fstat(f.fileno())) != mf[1]: raise OSError('清单已变化')
        manifest = f.read(mf[1][2]+1)
    doc = json.loads(manifest.decode('utf-8-sig'))
    if not isinstance(doc,dict) or type(doc.get('version')) is not int or doc['version']!=1 or not isinstance(doc.get('groups'),list) or not doc['groups']:
        raise ValueError('无效的 FastScope 记录清单')
    entries = [mf]; names = set()
    for g in doc['groups']:
        if not isinstance(g, dict):raise ValueError('无效的通道组')
        n, channels = g.get('file'), g.get('names')
        if not _leaf(n) or not n.lower().endswith('.bin') or n.casefold() in names or not isinstance(channels,list) or not channels or not all(isinstance(c,str) for c in channels):
            raise ValueError('记录中包含无效组名、通道或重复的数据文件')
        ep = file_entry(n)
        if ep[1][2] % (8*(len(channels)+1)):raise ValueError('记录有不完整的采样行：'+n)
        names.add(n.casefold());entries.append(ep)
    for n in ('layout.initial.json','layout.current.json'):
        if os.path.lexists(src/n):
            ep = file_entry(n)
            if ep[1][2] > 1048576:raise ValueError('布局超出大小限制')
            entries.append(ep)
    # Offline archives have no live/model ownership marker. H13 saves channel
    # choices there in a dedicated JSON. Recognize that schema, not arbitrary files.
    local=src/'fastscope.layout.json'
    if os.path.lexists(local):
        ep=file_entry(local.name)
        if ep[1][2]<=1048576:
            try:
                with local.open('rb') as f:
                    if _sig(os.fstat(f.fileno()))!=ep[1]:raise OSError('布局文件已变化')
                    cfg=json.loads(f.read(ep[1][2]+1).decode('utf-8-sig'))
                if isinstance(cfg,dict) and cfg.get('format')=='FastScopeLayout1' and isinstance(cfg.get('records'),list):
                    entries.append(ep)
            except (ValueError,RecursionError):pass
    # Optional per-run viewport, not a model ownership/activation marker. Only
    # include the current path-free schema, never absorb arbitrary sidecars.
    view=src/'fastscope.view.json'
    if os.path.lexists(view):
        ep=file_entry(view.name)
        if ep[1][2]<=65536:
            try:
                with view.open('rb') as f:
                    if _sig(os.fstat(f.fileno()))!=ep[1]:raise OSError('视图文件已变化')
                    v=json.loads(f.read(ep[1][2]+1).decode('utf-8'))
                if (isinstance(v,dict) and set(v)=={'format','x','follow','unit'} and
                    v['format']=='FastScopeRunView1' and type(v['follow']) is bool and
                    v['unit'] in ('auto','s','ms','µs','ns') and isinstance(v['x'],list) and
                    len(v['x'])==2 and all(type(x) in (int,float) and math.isfinite(x) for x in v['x'])
                    and v['x'][0]<v['x'][1] and math.isfinite(v['x'][1]-v['x'][0])):
                    entries.append(ep)
            except (ValueError,OverflowError):pass
    entries.append(done)
    total=sum(sig[2] for _,sig in entries);count=0
    if progress:progress(0,total)
    stage=Path(tempfile.mkdtemp(prefix='.fastscope-export-',dir=dst.parent))
    try:
        for f,sig in entries:
            _dirs(src)
            if _sig(_check(f))!=sig: raise OSError('源记录已变化：'+f.name)
            with f.open('rb') as reader, (stage/f.name).open('xb') as writer:
                if _sig(os.fstat(reader.fileno()))!=sig: raise OSError('源记录已变化：'+f.name)
                remaining=sig[2]
                while remaining:
                    buf=reader.read(min(4*1024*1024,remaining))
                    if not buf: raise OSError('源记录提前结束：'+f.name)
                    writer.write(buf);count+=len(buf);remaining-=len(buf)
                    if progress:progress(count,total)
                if reader.read(1) or _sig(os.fstat(reader.fileno()))!=sig: raise OSError('复制期间源记录已变化：'+f.name)
        _dirs(dst.parent);_dirs(src)
        for f,sig in entries:
            if _sig(_check(f))!=sig: raise OSError('保存期间源文件已改变：'+f.name)
        _publish(stage,dst)
        stage=None
        return dst
    finally:
        if stage is not None:shutil.rmtree(stage)
