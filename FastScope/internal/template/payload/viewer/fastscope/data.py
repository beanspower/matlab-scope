"""Read FastScope v1 append-only interleaved float64 logs. NumPy only.

One Run owns a disposable, incremental on-disk peak pyramid under the OS temp
directory. Completed captures may also store one reusable peak cache. The first history overview
indexes preceding complete blocks; pan/zoom thereafter reads cached extrema.
No long-lived mapping of a live file (important for appenders on Windows).
"""
from pathlib import Path
import hashlib
import json
import math
import operator
import os
import struct
import tempfile
import threading
import numpy as np

_BASE, _FAN = 128, 8
_CHUNK = 4 * 1024 * 1024
_D = np.dtype("<f8")


def _empty():
    return np.empty(0, dtype=_D), np.empty(0, dtype=_D)


def _range(t0, t1):
    t0, t1 = float(t0), float(t1)
    if math.isnan(t0) or math.isnan(t1) or t1 < t0:
        raise ValueError("start and stop must be ordered (and not NaN)")
    return t0, t1


def _take(f, offset, n, shape):
    f.seek(offset)
    result = np.fromfile(f, _D, count=n)
    if result.size != n:
        raise IOError("FastScope recording or index changed during a read")
    return result.reshape(shape)


class _Group:
    def __init__(self, path, width, cache, gid):
        self.path, self.width, self.gid, self.cache = path, width, gid, cache
        self.stride = 8 * (width + 1)
        self.block_bytes = width * 6 * 8  # each extremum stores row, time, value
        self.count = 0
        self.limits = None
        self.levels = []  # number of complete summarized buckets per level
        self.identity = None
        self.last_overview = None  # reuse pyramid slice across visible channels

    def index(self, level):
        return self.cache / ("%d-%d.idx" % (self.gid, level))

    def observe(self):
        try:
            s = self.path.stat()
            n, identity = s.st_size // self.stride, (s.st_dev, s.st_ino)
        except FileNotFoundError:
            n, identity = 0, None
        return n, identity

    def apply(self, n, identity):
        reset = n < self.count or identity != self.identity
        if n == self.count and not reset:
            return False
        if reset:
            self.last_overview = None
            for level in range(len(self.levels)):
                self.index(level).unlink(missing_ok=True)
            self.levels = []
        if n:
            with self.path.open("rb") as f:
                first, last = self.at(f, 0), self.at(f, n - 1)
            if not (math.isfinite(first) and math.isfinite(last) and first <= last):
                raise ValueError("invalid timestamps in " + self.path.name)
            self.limits = (first, last)
        else:
            self.limits = None
        changed = n != self.count or (reset and n > 0)
        self.count, self.identity = n, identity
        return changed

    def at(self, f, i):
        f.seek(i * self.stride)
        b = f.read(8)
        if len(b) != 8:
            raise IOError("recording shortened during lookup")
        return struct.unpack("<d", b)[0]

    def bisect(self, f, t, right=False):
        lo, hi = 0, self.count
        while lo < hi:
            mid = (lo + hi) // 2
            val = self.at(f, mid)
            if val < t or (right and val == t):
                lo = mid + 1
            else:
                hi = mid
        return lo

    def interval(self, f, t0, t1):
        return self.bisect(f, t0), self.bisect(f, t1, True)

    def rows(self, f, a, b):
        return _take(f, a * self.stride, (b - a) * (self.width + 1),
                     (b - a, self.width + 1))

    def cache_rows(self, level, a, b):
        with self.index(level).open("rb") as f:
            return _take(f, a * self.block_bytes, (b - a) * self.width * 6,
                         (b - a, self.width, 2, 3))

    def build(self, raw, stop, progress=None):
        # Every published cache entry summarizes a complete immutable bucket.
        size, level = _BASE, 0
        done = total = 0
        if progress is not None:
            unit, lev = _BASE, 0
            while unit <= stop:
                previous = self.levels[lev] if lev < len(self.levels) else 0
                per_bucket = _BASE*self.stride if lev == 0 else _FAN*self.block_bytes
                total += max(0, stop//unit-previous)*per_bucket
                unit, lev = unit*_FAN, lev+1
            if total: progress(0,total)
        chan = np.arange(self.width)[None, :]
        while size <= stop:
            if len(self.levels) == level:
                self.levels.append(0)
            a, end = self.levels[level], stop // size
            if a >= end:
                size *= _FAN
                level += 1
                continue
            batch = max(1, _CHUNK // (_BASE * self.stride if not level
                                       else _FAN * self.block_bytes))
            dest = self.index(level)
            with dest.open("r+b" if dest.exists() else "w+b") as out:
                # If a prior write ran out of disk space, discard the unpublished
                # partial cache entry before retrying. Never modify the recording.
                out.seek(a * self.block_bytes)
                out.truncate()
                while a < end:
                    b = min(end, a + batch)
                    ix = np.arange(b-a)[:, None]
                    result = np.empty((b-a, self.width, 2, 3), dtype=_D)
                    if not level:
                        rows = self.rows(raw, a * size, b * size).reshape(
                            b-a, size, self.width+1)
                        ts, vals = rows[:, :, 0], rows[:, :, 1:]
                        if not np.isfinite(ts).all() or np.any(np.diff(ts.ravel()) < 0):
                            raise ValueError("timestamps must be finite and nondecreasing")
                        if a and ts[0,0]<self.at(raw,a*size-1):raise ValueError("timestamps out of order across blocks")
                        finite = np.isfinite(vals)
                        for k in range(2):
                            idx = (np.where(finite, vals, np.inf).argmin(axis=1)
                                   if k == 0 else np.where(finite, vals, -np.inf).argmax(axis=1))
                            result[:, :, k, 0] = (ix+a)*size + idx
                            result[:, :, k, 1] = ts[ix, idx]
                            y = vals[ix, idx, chan]
                            result[:, :, k, 2] = np.where(np.isfinite(y), y, np.nan)
                    else:
                        prev = self.cache_rows(level-1, a*_FAN, b*_FAN).reshape(
                            b-a, _FAN, self.width, 2, 3)
                        for k in range(2):
                            v = prev[..., k, 2]
                            idx = (np.where(np.isfinite(v), v, np.inf).argmin(axis=1)
                                   if k == 0 else np.where(np.isfinite(v), v, -np.inf).argmax(axis=1))
                            result[:, :, k, :] = prev[ix, idx, chan, k, :]
                    result.tofile(out)
                    processed = b - a
                    a = b
                    self.levels[level] = b
                    if progress is not None:
                        done += processed*(_BASE*self.stride if level == 0 else _FAN*self.block_bytes)
                        progress(done,total)
            size *= _FAN
            level += 1

    def selected_cache(self, level, a, b, channel):
        # cap interleaved IO: one overview of a 64-channel log need not bring
        # the 63 hidden channels into memory all at once.
        key = (level,a,b)
        if self.last_overview is not None and self.last_overview[0] == key:
            return self.last_overview[1][:,channel]
        if (b-a)*self.block_bytes <= 4*_CHUNK and b-a >= _FAN:
            all_channels = self.cache_rows(level,a,b)
            self.last_overview = key,all_channels
            return all_channels[:,channel]
        chunk = max(1, _CHUNK // self.block_bytes)
        return np.concatenate([self.cache_rows(level, p, min(b, p+chunk))[:,channel].copy()
                               for p in range(a,b,chunk)])

    @staticmethod
    def combine(entries):
        """Collapse n adjacent buckets to one low/high pair."""
        lo, hi = entries[:, 0], entries[:, 1]
        return np.stack((lo[np.where(np.isfinite(lo[:,2]),lo[:,2],np.inf).argmin()],
                         hi[np.where(np.isfinite(hi[:,2]),hi[:,2],-np.inf).argmax()]))

    @staticmethod
    def reduce_pairs(entries, edges):
        """Ordered first occurrence of each per-bin extremum, in one NumPy pass."""
        starts, lengths = edges[:-1], np.diff(edges)
        out = np.empty((len(starts),2,3),dtype=_D)
        indices = np.arange(len(entries))
        for k in range(2):
            v = entries[:,k,2]
            v = np.where(np.isfinite(v),v,np.inf if k==0 else -np.inf)
            ext = (np.minimum if k==0 else np.maximum).reduceat(v,starts)
            first = np.minimum.reduceat(np.where(v==np.repeat(ext,lengths),indices,len(v)),starts)
            out[:,k] = entries[first,k]
        return out

    def raw_pairs(self, raw, edges, ch):
        # Avoid a file seek for every screen-space bin. Memory bounded by the
        # user's output budget and a few MiB of input independent of log length.
        result = np.empty((len(edges)-1,2,3), dtype=_D)
        j = 0
        chunk = max(1,_CHUNK//self.stride)
        while j < len(edges)-1:
            a = int(edges[j])
            k = max(j+1,int(np.searchsorted(edges,a+chunk,side="right"))-1)
            b = int(edges[k])
            rows = self.rows(raw,a,b)
            v = rows[:,ch+1]
            ids = np.arange(b-a)
            starts, sizes = edges[j:k]-a, np.diff(edges[j:k+1])
            for which in range(2):
                w = np.where(np.isfinite(v),v,np.inf if which==0 else -np.inf)
                extremum = (np.minimum if which==0 else np.maximum).reduceat(w,starts)
                first = np.minimum.reduceat(np.where(w==np.repeat(extremum,sizes),ids,b-a),starts)
                result[j:k,which,0] = a+first
                result[j:k,which,1] = rows[first,0]
                result[j:k,which,2] = np.where(np.isfinite(v[first]),v[first],np.nan)
            j = k
        return result

    def edge(self, raw, a, b, ch, level):
        """Exactly summarize an arbitrary edge without scanning a whole large bucket."""
        if level < 0:
            rows = self.rows(raw, a, b)
            v = rows[:,ch+1]
            j = [np.where(np.isfinite(v),v,np.inf).argmin(),
                 np.where(np.isfinite(v),v,-np.inf).argmax()]
            return np.column_stack((a+np.asarray(j), rows[j,0],
                                    np.where(np.isfinite(v[j]),v[j],np.nan)))
        size = _BASE * _FAN**level
        l, r = (a+size-1)//size, b//size
        if l >= r:
            return self.edge(raw, a, b, ch, level-1)
        parts = []
        if a < l*size:
            parts.append(self.edge(raw,a,l*size,ch,level-1)[None])
        parts.append(self.selected_cache(level,l,r,ch))
        if r*size < b:
            parts.append(self.edge(raw,r*size,b,ch,level-1)[None])
        return self.combine(np.concatenate(parts))

    def view(self, raw, a, b, ch, budget, progress=None):
        if b <= a:
            return _empty()
        n = b-a
        if n <= budget:
            vals = self.rows(raw,a,b)
            return vals[:,0].copy(), vals[:,ch+1].copy()
        # Two slots for true endpoints; the rest for ordered minimum/maximum pairs.
        buckets = (budget-2)//2
        target = n // buckets
        level, size = -1, 1
        if target >= _BASE:
            size, level = _BASE, 0
            while size*_FAN <= target:
                size *= _FAN
                level += 1
            self.build(raw,b,progress)
        if level < 0:
            # n < 128 * buckets; bound raw memory (chunk by bin, not by viewport).
            edges = np.linspace(a,b,buckets+1,dtype=np.int64)
            pairs = self.raw_pairs(raw,edges,ch)
        else:
            l, r = (a+size-1)//size, b//size
            pieces = []
            if a < l*size:
                pieces.append(self.edge(raw,a,l*size,ch,level-1)[None])
            if l < r:
                pieces.append(self.selected_cache(level,l,r,ch))
            if r*size < b:
                pieces.append(self.edge(raw,r*size,b,ch,level-1)[None])
            all_buckets = np.concatenate(pieces)
            edges = np.linspace(0,len(all_buckets),min(buckets,len(all_buckets))+1,dtype=np.int64)
            pairs = self.reduce_pairs(all_buckets,edges)
        first, last = self.rows(raw,a,a+1)[0], self.rows(raw,b-1,b)[0]
        endpoints = [[a,first[0],first[ch+1]], [b-1,last[0],last[ch+1]]]
        points = np.concatenate((np.asarray(endpoints), np.asarray(pairs).reshape(-1,3)))
        points = points[np.argsort(points[:,0],kind='stable')]
        points = points[np.r_[True, np.diff(points[:,0]) != 0]]
        return points[:,1].copy(), points[:,2].copy()


    def view_many(self,raw,a,b,channels,budget,progress):
        # Preserve the H12 bin boundaries, extrema, ordering and endpoint policy.
        channels=list(channels); n=b-a
        if n<=0:return {c:_empty() for c in channels}
        if n<=budget:
            row=self.rows(raw,a,b)
            return {c:(row[:,0].copy(),row[:,c+1].copy()) for c in channels}
        buckets=(budget-2)//2;target=n//buckets
        indexed=target>=_BASE
        if indexed:
            sz=_BASE;lev=0
            while sz*_FAN<=target:sz*=_FAN;lev+=1
            self.build(raw,b,progress)
            left=(a+sz-1)//sz;right=b//sz
            prefix=int(a<left*sz);suffix=int(right*sz<b)
            count=prefix+right-left+suffix
            edges=np.linspace(0,count,min(count,buckets)+1,dtype=np.int64)
            # Small ragged edges consume fewer than 2*fan nodes per level.
            def edgeblock(lo,hi):
                arr=np.empty((1,self.width,2,3))
                for c in channels:arr[0,c]=self.edge(raw,lo,hi,c,lev-1)
                return arr
            unit=self.block_bytes
        else:
            edges=np.linspace(a,b,buckets+1,dtype=np.int64);unit=self.stride
        parts={c:[] for c in channels}
        j=0
        while j<len(edges)-1:
            low=int(edges[j]);k=max(j+1,int(np.searchsorted(edges,low+max(1,_CHUNK//unit),side='right'))-1)
            hi=int(edges[k]);local=edges[j:k+1]-low
            if indexed:
                spans=[]
                if prefix and low==0:spans.append(edgeblock(a,left*sz))
                first=max(0,low-prefix);last=min(right-left,hi-prefix)
                if last>first:spans.append(self.cache_rows(lev,left+first,left+last))
                if suffix and hi==count:spans.append(edgeblock(right*sz,b))
                tile=spans[0] if len(spans)==1 else np.concatenate(spans)
                for c in channels:parts[c].append(self.reduce_pairs(tile[:,c],local))
            else:
                tile=self.rows(raw,low,hi);ids=np.arange(len(tile));sizes=np.diff(local)
                for c in channels:
                    v=tile[:,c+1];out=np.empty((len(sizes),2,3))
                    for q in (0,1):
                        w=np.where(np.isfinite(v),v,np.inf if q==0 else -np.inf)
                        ext=(np.minimum if q==0 else np.maximum).reduceat(w,local[:-1])
                        idx=np.minimum.reduceat(np.where(w==np.repeat(ext,sizes),ids,len(v)),local[:-1])
                        out[:,q,0]=low+idx;out[:,q,1]=tile[idx,0];out[:,q,2]=np.where(np.isfinite(v[idx]),v[idx],np.nan)
                    parts[c].append(out)
            j=k
        f=self.rows(raw,a,a+1)[0];l=self.rows(raw,b-1,b)[0];out={}
        for c in channels:
            pp=np.concatenate(parts[c]).reshape(-1,3)
            pts=np.vstack(([a,f[0],f[c+1]],[b-1,l[0],l[c+1]],pp))
            pts=pts[np.argsort(pts[:,0],kind='stable')];pts=pts[np.r_[True,np.diff(pts[:,0])!=0]]
            out[c]=pts[:,1].copy(),pts[:,2].copy()
        return out


class Run:
    """One recording. Call refresh() periodically, close() to release peak cache.

    read endpoints are inclusive. Max points must be >=4; count includes both
    extrema and endpoints. Channel stats are exact sample-based mean/RMS, while
    integral, time_mean and time_rms weight the original (possibly uneven)
    timestamps. Only adjacent finite points participate in integration; boundaries
    are not extrapolated/interpolated. Non-finite sample values are not extrema.
    Zoomed out views show finite peaks; isolated non-finite gaps inside a mixed
    bucket are not visible until zoomed in. Methods serialize within each Run.
    """
    def __init__(self, path, *, snapshot=False):
        self._pinned = snapshot is not False
        self._sealed = False
        p = Path(path)
        manifest = p if p.is_file() else p / "manifest.json"
        raw_manifest=manifest.read_bytes(); self._manifest_sha=hashlib.sha256(raw_manifest).hexdigest()
        self._peak_token=None; self.peak_cache_status="live"
        doc = json.loads(raw_manifest.decode("utf-8-sig"))
        if doc.get("version") != 1 or not isinstance(doc.get("groups"),list):
            raise ValueError("invalid FastScope v1 manifest")
        self.path = manifest.parent.resolve()
        self._lock = threading.RLock()
        self._temp = tempfile.TemporaryDirectory(prefix="fastscope-index-",
                                                  dir=os.environ.get("FASTSCOPE_INDEX_DIR") or None)
        self._closed = False
        self._groups, self._lookup = [], {}
        self.channels = []
        try:
            seen_paths = set()
            for i,g in enumerate(doc["groups"]):
                names, rel = g["names"], g["file"]
                if not isinstance(names,list) or not names or not all(isinstance(n,str) for n in names):
                    raise ValueError("group names must be a non-empty string array")
                path = (self.path / rel).resolve()
                if self.path not in path.parents or path in seen_paths or Path(rel).is_absolute():
                    raise ValueError("group path must be unique and relative to the run")
                seen_paths.add(path)
                gr = _Group(path,len(names),Path(self._temp.name),i)
                self._groups.append(gr)
                for j,n in enumerate(names):
                    base = n.strip() or ("Ch%d" % (j+1))
                    name = base
                    k = 2
                    while name in self._lookup:
                        name = "%s [%d]" % (base,k)
                        k += 1
                    self._lookup[name] = gr,j
                    self.channels.append(name)
            self._advance(None if isinstance(snapshot,bool) else snapshot)
        except BaseException:
            self.close()
            raise

    def _check(self):
        if self._closed:
            raise RuntimeError("recording is closed")

    def close(self):
        with self._lock:
            if not self._closed:
                self._temp.cleanup()
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _advance(self, limits=None):
        # Observe all per-group EOFs before inspecting any timestamp or indexing.
        # The writer is never paused: the vector is one logical read boundary,
        # not a simultaneous physical sample across independent sample rates.
        sealed=(self.path/'done').is_file()
        seen=[g.observe() for g in self._groups]
        counts=tuple(n for n,_ in seen) if limits is None else tuple(map(operator.index,limits))
        if len(counts)!=len(seen) or any(n<0 or n>seen[i][0] for i,n in enumerate(counts)):
            raise ValueError('Snapshot row limits do not match the recording')
        if self._pinned and any(g.identity is not None and (ident!=g.identity or physical<g.count)
                                for g,(physical,ident) in zip(self._groups,seen)):
            raise IOError('Recording was replaced or truncated; reopen it.')
        changed=False
        for g,n,(_,ident) in zip(self._groups,counts,seen):
            changed=g.apply(n,ident) or changed
        sealed=sealed and all(n==actual for n,(actual,_) in zip(counts,seen))
        if changed or sealed!=self._sealed:
            self._peak_token=None;self.peak_cache_status='live'
        seal_changed=sealed!=self._sealed;self._sealed=sealed
        return changed or seal_changed

    def snapshot_counts(self):
        """Immutable complete-row vector suitable for an independent measurement reader."""
        with self._lock:
            self._check();return tuple(g.count for g in self._groups)

    def snapshot_complete(self):
        """True only when the completion marker preceded this full row vector."""
        with self._lock:
            self._check();return self._sealed

    def set_snapshot(self,counts):
        with self._lock:
            self._check()
            self._pinned=True
            return self._advance(counts)

    def refresh_snapshot(self):
        """Explicitly advance to currently complete rows, never follow while indexing."""
        with self._lock:
            self._check();return self._advance()

    def refresh(self):
        """Legacy readers advance; pinned viewers only advance by refresh_snapshot()."""
        with self._lock:
            self._check();return False if self._pinned else self._advance()

    def bounds(self):
        with self._lock:
            self._check()
            limits = [g.limits for g in self._groups if g.limits is not None]
            return (min(l[0] for l in limits),max(l[1] for l in limits)) if limits else None

    def prepare_index(self,progress=None):
        from . import peaks
        with self._lock:
            self._check();self.refresh()
            if self._pinned and not self._sealed:
                return peaks.prepare_prefix(self,progress)
            return peaks.prepare(self,progress)

    def read_many(self,channels,start,stop,max_points=4096,*,progress=None):
        start,stop=_range(start,stop);budget=operator.index(max_points)
        if budget<4:raise ValueError("max_points must be at least 4")
        with self._lock:
            self._check();groups={};output={}
            for name in dict.fromkeys(channels):
                g,c=self._lookup[name];groups.setdefault(g,{})[c]=name
            for g,cols in groups.items():
                if not g.count:
                    output.update((name,_empty()) for name in cols.values());continue
                with g.path.open('rb') as f:
                    a,b=g.interval(f,start,stop)
                    for c,xy in g.view_many(f,a,b,cols,budget,progress).items():output[cols[c]]=xy
            return output

    def read_display_many(self,channels,start,stop,max_points=4096,*,modes=None,edges=None,progress=None):
        """Display-only clipping. Real interior extrema unchanged; at most two additional
        vertices per channel. Optional edges maps name to (left_added,right_added,mode)
        for drawing real-sample markers separately. Never extrapolate past snapshot.
        """
        start,stop=_range(start,stop);budget=operator.index(max_points)
        if budget<4:raise ValueError("max_points must be at least 4")
        modes=modes or {};out={}
        with self._lock:
            self._check();groups={}
            for name in dict.fromkeys(channels):
                g,c=self._lookup[name];groups.setdefault(g,{})[c]=name
            for g,cols in groups.items():
                if not g.count or start>g.limits[1] or stop<g.limits[0]:
                    for name in cols.values():
                        out[name]=_empty()
                        if edges is not None:edges[name]=(0,0,'zoh' if modes.get(name)=='zoh' else 'linear')
                    continue
                with g.path.open('rb') as f:
                    a,b=g.interval(f,start,stop)
                    view=g.view_many(f,a,b,cols,budget,progress)
                    # At most four full Mux rows, shared by all channels; duplicate
                    # times already partitioned by left/right inclusive bisects.
                    pairs={}
                    for t,i in ((start,a),(stop,b)):
                        if 0<i<g.count and i not in pairs:pairs[i]=g.rows(f,i-1,i+1)
                    def pair(t,i):
                        r=pairs.get(i)
                        return r if r is not None and r[0,0]<t<r[1,0] else None
                    left=pair(start,a);right=pair(stop,b) if stop!=start else None
                    for c,name in cols.items():
                        x,y=view[c];mode=modes.get(name,'auto');v=c+1
                        if mode=='auto':
                            vs=[y]+[q[:,v] for q in (left,right) if q is not None]
                            finite=[z[np.isfinite(z)] for z in vs]
                            mode='zoh' if all(((z==0)|(z==1)).all() for z in finite) and any((z==0).any() for z in finite) and any((z==1).any() for z in finite) else 'linear'
                        def ordinate(t,q):
                            y0,y1=q[:,v]
                            if not np.isfinite(y0):return np.nan
                            if mode=='zoh':return y0
                            if not np.isfinite(y1):return np.nan
                            u=(t-q[0,0])/(q[1,0]-q[0,0]);return (1-u)*y0+u*y1
                        if left is not None or right is not None:
                            xx=[];yy=[]
                            if left is not None:xx.append([start]);yy.append([ordinate(start,left)])
                            xx.append(x);yy.append(y)
                            if right is not None:xx.append([stop]);yy.append([ordinate(stop,right)])
                            x=np.concatenate(xx);y=np.concatenate(yy)
                        out[name]=(x,y)
                        if edges is not None:edges[name]=(int(left is not None),int(right is not None),mode)
        return out

    def read(self,channel,start,stop,max_points=4096,*,progress=None):
        """Optional progress(done,total) reports bytes indexed across raw and cache levels."""
        start, stop = _range(start,stop)
        budget = operator.index(max_points)
        if budget < 4:
            raise ValueError("max_points must be at least 4")
        with self._lock:
            self._check()
            g,ch = self._lookup[channel]
            if not g.count:
                return _empty()
            with g.path.open("rb") as f:
                a,b = g.interval(f,start,stop)
                return g.view(f,a,b,ch,budget,progress)

    def raw(self, channel, start, stop, max_samples=2_000_000):
        """Return the exact inclusive original samples, never a display envelope.

        Hard output cap: ValueError if exceeded, *before* allocating results.
        Read interleaved source rows in bounded chunks even for a wide Mux.
        """
        start,stop = _range(start,stop)
        cap = operator.index(max_samples)
        if cap < 0:
            raise ValueError("max_samples must be nonnegative")
        with self._lock:
            self._check()
            g,ch = self._lookup[channel]
            if not g.count:
                return _empty()
            with g.path.open("rb") as f:
                a,b = g.interval(f,start,stop)
                if b-a > cap:
                    raise ValueError("range has %d raw samples; limit is %d" % (b-a,cap))
                t = np.empty(b-a,dtype=_D)
                v = np.empty_like(t)
                chunk = max(1,_CHUNK//g.stride)
                for i in range(a,b,chunk):
                    stop_i = min(b,i+chunk)
                    rows = g.rows(f,i,stop_i)
                    t[i-a:stop_i-a] = rows[:,0]
                    v[i-a:stop_i-a] = rows[:,ch+1]
                return t,v

    def iter_raw(self, channel, start, stop, chunk_samples=65536, *, progress=None):
        """Yield independent time/value arrays; snapshots the range on first iteration.

        No shared lock is held across yield. For early termination, close the
        iterator or release it; the open reader is closed when iteration ends.
        """
        start,stop = _range(start,stop)
        chunk_samples = operator.index(chunk_samples)
        if chunk_samples < 1:
            raise ValueError("chunk_samples must be positive")
        with self._lock:
            self._check()
            g,ch = self._lookup[channel]
            if not g.count:
                return
            f = g.path.open("rb")
            try:
                a,b = g.interval(f,start,stop)
            except BaseException:
                f.close()
                raise
        with f:
            chunk = min(chunk_samples,max(1,_CHUNK//g.stride))
            for i in range(a,b,chunk):
                rows = g.rows(f,i,min(b,i+chunk))
                yield rows[:,0].copy(),rows[:,ch+1].copy()
                if progress is not None:progress(min(b,i+chunk)-a,b-a)

    def nearest_many(self,channels,t):
        """One original row lookup per data group. Same tie policy as nearest()."""
        t=float(t)
        if math.isnan(t):raise ValueError("invalid timestamp")
        with self._lock:
            self._check();groups={};out={}
            for name in dict.fromkeys(channels):
                g,c=self._lookup[name];groups.setdefault(g,{})[name]=c
            for g,cols in groups.items():
                if not g.count:
                    out.update((name,None) for name in cols);continue
                with g.path.open('rb') as f:
                    i=g.bisect(f,t)
                    if i==g.count or (i and t-g.at(f,i-1)<=g.at(f,i)-t):i-=1
                    row=g.rows(f,i,i+1)[0]
                    out.update((name,(float(row[0]),float(row[c+1]))) for name,c in cols.items())
            return out

    def nearest(self,channel,t):
        """Nearest raw sample. Ties use earlier time; exact duplicate times use their first row."""
        t = float(t)
        if math.isnan(t):
            raise ValueError("invalid timestamp")
        with self._lock:
            self._check()
            g,ch = self._lookup[channel]
            if not g.count:
                return None
            with g.path.open("rb") as f:
                i = g.bisect(f,t)
                if i == g.count or (i and t-g.at(f,i-1) <= g.at(f,i)-t):
                    i -= 1
                row = g.rows(f,i,i+1)[0]
                return float(row[0]),float(row[ch+1])

    def stats(self,channel,start,stop):
        start,stop = _range(start,stop)
        count, total, minimum, maximum = 0, 0, math.inf, -math.inf
        s, squares, integral, square_integral, duration = (0.,)*5
        with self._lock:
            self._check()
            g,ch = self._lookup[channel]
            if g.count:
                with g.path.open("rb") as f:
                    a,b = g.interval(f,start,stop)
                    total = b-a
                    chunk = max(1,_CHUNK//g.stride)
                    prev = None
                    for i in range(a,b,chunk):
                        r = g.rows(f,i,min(b,i+chunk))
                        t,v = r[:,0],r[:,ch+1]
                        valid = np.isfinite(v)
                        u = v[valid]
                        if u.size:
                            count += u.size
                            minimum = min(minimum,float(u.min()))
                            maximum = max(maximum,float(u.max()))
                            s += float(np.sum(u,dtype=np.float64))
                            squares += float(np.sum(u*u,dtype=np.float64))
                        if prev is not None:
                            t = np.r_[prev[0],t]
                            v = np.r_[prev[1],v]
                            valid = np.r_[np.isfinite(prev[1]),valid]
                        good = valid[1:] & valid[:-1]
                        dt = np.diff(t)[good]
                        u,w = v[:-1][good],v[1:][good]
                        duration += float(dt.sum())
                        integral += float(np.sum(dt*(u+w)*.5))
                        # Integral of squared linearly interpolated waveform.
                        square_integral += float(np.sum(dt*(u*u+u*w+w*w)/3))
                        prev = (t[-1],v[-1])
        nan = float("nan")
        return dict(count=int(count),total_count=total,
                    min=minimum if count else nan,max=maximum if count else nan,
                    mean=s/count if count else nan,rms=math.sqrt(squares/count) if count else nan,
                    integral=integral,duration=duration,
                    time_mean=integral/duration if duration else nan,
                    time_rms=math.sqrt(square_integral/duration) if duration else nan)
