"""H25 raw-snapshot calculator. No waveform-size limit; no plot decimation.

A pass reads at most a bounded number of original rows from each input group.
Reducers run inside-out on the same clipped reference time grid as H7. Frequency
uses original crossings and an exact order statistic, not an FFT or a sketch.
"""
import ast
from contextlib import ExitStack
import ctypes
import errno
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import time

import numpy as np
from .calculator import _parse, _BIN

_CHUNK = 65536
_MIB = 1024 * 1024


class CalculationCancelled(RuntimeError):
    pass


class CalculationResourceError(RuntimeError):
    pass


def _resource(kind):
    return CalculationResourceError(
        '计算' + ('内存不足' if kind == 'ram' else '临时磁盘空间不足或无法写入') +
        '。请' + ('释放内存' if kind == 'ram' else '释放临时目录所在磁盘的空间') +
        '，或选择“仅当前视窗”或“仅 X 双游标区间”重试；没有发布部分结果。')


def _available():
    """Usable RAM/commit headroom; do not require psutil in the embedded Viewer."""
    if os.name == 'nt':
        class Status(ctypes.Structure):
            _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32)] + [
                (s, ctypes.c_uint64) for s in ('physical', 'free', 'page', 'commit',
                                               'virt', 'freevirt', 'ext')]
        s = Status(); s.length = ctypes.sizeof(s)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return min(s.free, s.commit, s.freevirt)
    else:
        try:
            with open('/proc/meminfo') as f:
                for line in f:
                    if line.startswith('MemAvailable:'):
                        avail = int(line.split()[1]) * 1024
                        break
                else:
                    return None
            try:
                ceiling = Path('/sys/fs/cgroup/memory.max').read_text().strip()
                if ceiling != 'max':
                    # Reclaimable file cache isn't counted as private working memory.
                    cur = int(Path('/sys/fs/cgroup/memory.current').read_text())
                    stat = Path('/sys/fs/cgroup/memory.stat').read_text().splitlines()
                    cache = next((int(v.split()[1]) for v in stat if v.startswith('inactive_file ')),0)
                    avail = min(avail, max(0, int(ceiling)-cur+cache))
            except (OSError, ValueError):
                pass
            return avail
        except (OSError, ValueError):
            pass
    return None


class _Job:
    def __init__(self, progress, cancel, cost):
        self.progress, self.cancel, self.cost = progress, cancel, cost
        self.last_probe = -math.inf
        self.check()

    def check(self):
        if self.cancel and self.cancel():
            raise CalculationCancelled('已取消计算。')
        now = time.monotonic()
        if now - self.last_probe >= .25:
            self.last_probe = now
            avail = _available()
            budget = min(16*_MIB, avail//8) if avail is not None else 8*_MIB
            # Leave room for Python, Qt and one indivisible source row.
            if budget < max(65536, self.cost):
                raise _resource('ram')
            self.block = min(_CHUNK, max(1, budget//self.cost))

    def tick(self, n, total, label):
        self.check()
        if self.progress:
            self.progress(int(n), int(total), label)
        if self.cancel and self.cancel():
            raise CalculationCancelled('已取消计算。')


def _reserve(path, n):
    if shutil.disk_usage(path).free < n:
        raise _resource('disk')


def _write(f, x):
    try:
        x.tofile(f)
    except OSError as exc:
        raise _resource('disk') from exc


class _Input:
    def __init__(self, group, f, a, b, columns):
        self.g, self.f, self.a, self.b, self.cols = group, f, a, b, columns
        self.length = b-a
        self.first, self.last = group.at(f,a), group.at(f,b-1)
        self.duplicates = False

    def data(self, i, j):
        return self.g.rows(self.f,self.a+i,self.a+j)

    def get(self, rows):
        return {k:rows[:,col+1] for k,col in self.cols.items()}


class _Cursor:
    """Bounded forward-only operand alignment. Holds a single chunk and one seam row."""
    def __init__(self, src, t0, job):
        self.src, self.job = src, job
        i = src.g.bisect(src.f,float(t0),True)-1-src.a
        self.next = max(0,min(i,src.length-1))
        self.rows = None

    def _advance(self):
        self.job.check()
        s = self.src
        end = min(self.next+self.job.block,s.length)
        q = s.data(self.next,end)
        self.rows = q if self.rows is None else np.concatenate((self.rows[-1:],q),axis=0)
        self.next = end

    def align(self, t, linear):
        s = self.src
        out = {k:np.empty(len(t),dtype=float) for k in s.cols}
        i = 0
        while i < len(t):
            self.job.check()
            if self.rows is None:
                self._advance()
            tx = self.rows[:,0]
            # Don't resolve an exact equal timestamp until its last duplicate
            # is in the buffer (ZOH). np.interp handles infinities as in H7.
            j = len(t) if self.next == s.length else int(t.searchsorted(tx[-1],'left'))
            if j > i:
                part = t[i:j]
                if not linear:
                    indices = tx.searchsorted(part,'right')-1
                for k,col in s.cols.items():
                    v = self.rows[:,col+1]
                    out[k][i:j] = np.interp(part,tx,v) if linear else v[indices]
                i = j
            if i < len(t):
                # Sparse reference over a dense operand: jump directly to the
                # bracketing real samples instead of reading a long unused gap.
                horizon = min(self.next+self.job.block,s.length)-1
                if horizon >= self.next and t[i] > s.g.at(s.f,s.a+horizon):
                    left = s.g.bisect(s.f,float(t[i]),True)-1-s.a
                    if left >= self.next:
                        self.next = min(left,s.length-1); self.rows = None
                self._advance()
        return out


class _Grid:
    def __init__(self, stack, refs, values, start, stop, job, linear):
        self.job, self.linear = job, linear
        groups = {}
        for k in refs:
            src,ch = values[k]
            g,col = src._lookup[ch]
            groups.setdefault(g,{})[k] = col
        self.ins = []
        for g,cols in groups.items():
            job.check()
            f = stack.enter_context(g.path.open('rb'))
            info = os.fstat(f.fileno())
            if (g.identity is not None and (info.st_dev,info.st_ino) != g.identity) or info.st_size < g.count*g.stride:
                raise IOError('录波在读取前已被替换或截短，请重新打开。')
            a,b = g.interval(f,start,stop)
            if b <= a:
                raise ValueError('No recorded samples in this range: '+next(iter(cols)))
            self.ins.append(_Input(g,f,a,b,cols))
        ref = self.ins[0]
        needed = sum(s.length for s in self.ins)
        done = 0
        label = '核验原始时间轴'
        job.tick(0,needed,label)
        for s in self.ins:
            eq = s.length == ref.length
            prev = None
            i = 0
            while i < s.length:
                j = min(i+job.block,s.length)
                t = s.data(i,j)[:,0]
                if not np.all(np.isfinite(t)) or np.any(t[1:]<t[:-1]) or (prev is not None and t[0]<prev):
                    raise ValueError('Unsorted/nonfinite timestamps: '+next(iter(s.cols)))
                s.duplicates |= bool(np.any(t[1:]==t[:-1]) or (prev is not None and t[0]==prev))
                if eq and s is not ref:
                    eq = np.array_equal(t,ref.data(i,j)[:,0])
                prev = t[-1]
                job.tick(done+j,needed,label)
                i = j
            s.equal = eq
            if not eq and linear and s.duplicates:
                raise ValueError('Repeated operand timestamp: use ZOH or an equal grid.')
            done += s.length
        lo = max(s.first for s in self.ins); hi = min(s.last for s in self.ins)
        self.a = max(0, ref.g.bisect(ref.f,float(lo))-ref.a)
        self.b = min(ref.length,ref.g.bisect(ref.f,float(hi),True)-ref.a)
        self.n = self.b-self.a
        if self.n <= 0:
            raise ValueError('No common samples on the first signal time grid.')

    def chunks(self, phase):
        job = self.job; ref = self.ins[0]
        job.tick(0,self.n,phase)
        t0 = ref.g.at(ref.f,ref.a+self.a)
        cursors = {s:_Cursor(s,t0,job) for s in self.ins if not s.equal}
        i = self.a
        while i < self.b:
            j = min(i+job.block,self.b)
            r = ref.data(i,j); t = r[:,0]; v = ref.get(r)
            for s in self.ins[1:]:
                v.update(s.get(s.data(i,j)) if s.equal else cursors[s].align(t,self.linear))
            yield t,v
            i = j
            job.tick(i-self.a,self.n,phase)


def _reducer(n):
    return isinstance(n,ast.Call) and len(n.args)==1 and n.func.id not in ('abs','sqrt')


def _eval(n, v, scalars):
    if _reducer(n):
        return scalars[n]
    if isinstance(n,ast.Name):
        return v[n.id]
    if isinstance(n,ast.Constant):
        return float(n.value)
    if isinstance(n,ast.UnaryOp):
        a = _eval(n.operand,v,scalars)
        return -a if isinstance(n.op,ast.USub) else a
    if isinstance(n,ast.BinOp):
        return _BIN[type(n.op)](_eval(n.left,v,scalars),_eval(n.right,v,scalars))
    op = n.func.id
    args = [_eval(a,v,scalars) for a in n.args]
    return {'abs':np.abs,'sqrt':np.sqrt,'min':np.minimum,'max':np.maximum}[op](*args)


def _wave(n):
    if _reducer(n): return False
    if isinstance(n,ast.Name): return True
    if isinstance(n,ast.Call): return any(_wave(a) for a in n.args)
    return any(_wave(a) for a in ast.iter_child_nodes(n))


def _nodes(n, order):
    for child in ast.iter_child_nodes(n):
        _nodes(child,order)
    if _reducer(n):
        if not _wave(n.args[0]): raise ValueError(n.func.id+' requires a waveform operand.')
        order.append(n)


def _median(f, count, job, label):
    """Select the middle positive float64 bit keys exactly by most-significant digit.
    Two adjacent ranks (even count) cost <=8 sequential scans and two 256-bin tables.
    """
    if count <= job.block:
        f.seek(0)
        x = np.fromfile(f,'<f8',count=count)
        if len(x)!=count: raise IOError('临时周期文件不完整')
        m = float(np.median(x,overwrite_input=True))
        job.tick(count,count,label)
        return m
    ranks = [(0,(count-1)//2),(0,count//2)]
    for byte in range(8):
        shift = 56-byte*8
        hist = {p:np.zeros(256,dtype=np.int64) for p,_ in ranks}
        f.seek(0); done=0
        phase = label+'（%d/8）'%(byte+1)
        job.tick(0,count,phase)
        while done < count:
            n = min(job.block,count-done)
            keys = np.fromfile(f,'<u8',count=n)
            if len(keys)!=n: raise IOError('临时周期文件不完整')
            for p,h in hist.items():
                k = keys if byte==0 else keys[(keys>>(shift+8))==p]
                d = ((k>>shift)&255).astype(np.intp)
                h += np.bincount(d,minlength=256)
            done += n; job.tick(done,count,phase)
        nxt = []
        for p,r in ranks:
            cumul = hist[p].cumsum()
            d = int(np.searchsorted(cumul,r,side='right'))
            nxt.append((p*256+d,r-(int(cumul[d-1]) if d else 0)))
        ranks = nxt
    result = np.array([p for p,_ in ranks],dtype='<u8').view('<f8')
    return float(np.mean(result))


def _reduce(n,grid,scalars,label,directory):
    op = n.func.id; arg = n.args[0]; mode = grid.linear
    minimum,maximum = np.inf,-np.inf
    first_t = prev_t = prev_y = None
    area = comp = 0.
    for t,v in grid.chunks(label):
        y = np.asarray(_eval(arg,v,scalars),dtype=float)
        if not np.all(np.isfinite(y)):
            raise ValueError(op+' requires finite samples; select another interval.')
        if op in ('max','min','freq','frequency'):
            minimum = min(minimum,float(np.min(y))); maximum = max(maximum,float(np.max(y)))
        else:
            if prev_t is not None:
                t = np.r_[prev_t,t]; y = np.r_[prev_y,y]
            if first_t is None: first_t = t[0]
            dt = np.diff(t); u,w = y[:-1],y[1:]
            weight = ((u*u+u*w+w*w)/3 if mode else u*u) if op=='rms' else (.5*(u+w) if mode else u)
            # Compensated sum across chunks, same piecewise model as H7.
            term = float(np.sum(dt*weight))
            new = area+term
            comp += ((area-new)+term) if abs(area)>=abs(term) else ((term-new)+area)
            area = new
            prev_t,prev_y = t[-1],y[-1]
    if op=='min': return minimum
    if op=='max': return maximum
    if op not in ('freq','frequency'):
        span = prev_t-first_t
        if not span>0: raise ValueError(op+' requires a nonzero sample time span.')
        val = area+comp
        if op=='integral': return val
        return np.sqrt(val/span) if op=='rms' else val/span
    level = (minimum+maximum)*.5
    count = 0; crossing = None; prev_t=prev_y=None
    with tempfile.TemporaryFile(dir=directory) as periods:
        for t,v in grid.chunks(label+'：提取上升沿'):
            y = np.asarray(_eval(arg,v,scalars),dtype=float)
            if prev_t is not None:
                t = np.r_[prev_t,t]; y = np.r_[prev_y,y]
            idx = np.flatnonzero((y[:-1]<level)&(y[1:]>=level))
            ts = t[idx]+(level-y[idx])/(y[idx+1]-y[idx])*(t[idx+1]-t[idx]) if mode else t[idx+1]
            if len(ts):
                d = np.diff(ts if crossing is None else np.r_[crossing,ts])
                if np.any(d<=0) or not np.all(np.isfinite(d)):
                    raise ValueError('Need two distinct finite rising crossings for frequency.')
                if len(d):
                    _write(periods,d.astype('<f8',copy=False))
                    count += len(d)
                crossing = ts[-1]
            prev_t,prev_y = t[-1],y[-1]
        if not count: raise ValueError('Need at least two distinct rising crossings for frequency.')
        periods.flush()
        return 1/_median(periods,count,grid.job,label+'：精确周期中位数')


def _run(expression,values,start,stop,name,alignment,directory,progress,cancel):
    node,refs = _parse(expression,values)
    if start is None and stop is None:
        bounds = [values[k][0].bounds() for k in refs]
        if any(b is None for b in bounds): raise ValueError('来源快照尚无数据')
        start = min((b[0] for b in bounds),default=0.)
        stop = max((b[1] for b in bounds),default=0.)
    if alignment not in ('zoh','linear') or not (np.isfinite(start) and np.isfinite(stop) and start<=stop):
        raise ValueError('Invalid range/alignment.')
    if not isinstance(name,str) or not name.strip() or len(name)>256 or any(ord(c)<32 for c in name):
        raise ValueError('Invalid result name.')
    directory = Path(directory if directory is not None else tempfile.gettempdir())
    groups = {values[k][0]._lookup[values[k][1]][0] for k in refs}
    # Includes interleaved input, rolling aligners, result and NumPy temporaries.
    cost = 4*sum(g.stride for g in groups)+8*(32+8*len(refs)+sum(1 for _ in ast.walk(node)))
    job = _Job(progress,cancel,cost)
    order=[]; _nodes(node,order)
    scalars={}
    with ExitStack() as stack, np.errstate(all='ignore'):
        grid = _Grid(stack,refs,values,start,stop,job,alignment=='linear') if refs else None
        for i,n in enumerate(order):
            label = '统计 %d/%d：%s'%(i+1,len(order),n.func.id)
            scalars[n] = _reduce(n,grid,scalars,label,directory)
        if not _wave(node):
            out = _eval(node,{},scalars)
            if not np.isfinite(out): raise ValueError('Nonfinite scalar result (domain, division by zero, or overflow).')
            job.tick(1,1,'完成标量计算')
            return float(out)
        _reserve(directory,16*grid.n+4096)
        dest = Path(tempfile.mkdtemp(prefix='FastScope_calc_',dir=directory))
        try:
            finite = False
            with (dest/'group0.bin').open('wb') as f:
                for t,v in grid.chunks('生成计算波形'):
                    y = np.asarray(_eval(node,v,scalars),dtype=float)
                    mask = np.isfinite(y); finite |= bool(mask.any())
                    _write(f,np.column_stack((t,np.where(mask,y,np.nan))).astype('<f8',copy=False))
            if not finite: raise ValueError('No finite result samples in this range.')
            doc={'version':1,'groups':[{'file':'group0.bin','names':[name]}],
                 'calculation':{'expression':expression,'alignment':alignment,'reference':refs[0],
                                'requested_range_s':[start,stop],'output_samples':grid.n}}
            (dest/'manifest.json').write_text(json.dumps(doc,ensure_ascii=True),encoding='ascii')
            job.check()
            (dest/'done').touch()
            return dest
        except BaseException:
            shutil.rmtree(dest); raise


def calculate_snapshot(expression,values,start,stop,name,alignment,directory,progress=None,cancel=None):
    """Return a finite scalar or a newly completed recording directory owned by caller.
    progress(done,total,phase) counts actual rows in each named phase. cancel()->bool.
    """
    try:
        return _run(expression,values,start,stop,name,alignment,directory,progress,cancel)
    except MemoryError as exc:
        raise _resource('ram') from exc
    except OSError as exc:
        if exc.errno in (errno.ENOSPC,getattr(errno,'EDQUOT',-1)) or getattr(exc,'winerror',None) in (39,112):
            raise _resource('disk') from exc
        if exc.errno == errno.ENOMEM or getattr(exc,'winerror',None) in (8,14,1455):
            raise _resource('ram') from exc
        raise
