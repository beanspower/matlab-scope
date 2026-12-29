"""Local peak cache, v1. A cache hit never needs a full source hash; metadata and
sample fingerprints identify an ordinary immutable completed recording, not hostile
edits deliberately preserving metadata. Never modify recording data."""
import hashlib,json,os,stat,tempfile
from pathlib import Path
import numpy as np

MAGIC=b'FastScope.peaks.v1\n'
CACHE='.fastscope-peaks-v1.cache'
CHUNK=4*1024*1024
def regular(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or getattr(s,'st_file_attributes',0)&1024:raise OSError('not a regular file')
    return s

def snapshot(run):
    m=run.path/'manifest.json';d=run.path/'done'
    if not d.is_file():return None
    ds=regular(d)
    if ds.st_size:raise ValueError('invalid recording completion marker')
    manifest=hashlib.sha256(m.read_bytes()).hexdigest()
    if manifest!=run._manifest_sha:raise ValueError('Recording manifest changed; reopen the recording.')
    parts=[manifest,str(run.path),[ds.st_dev,ds.st_ino,ds.st_mtime_ns],128,8,'little-float64-row-time-value']
    entries=[]
    for g in run._groups:
        ss=regular(g.path);n=ss.st_size
        if n%g.stride or n//g.stride!=g.count:raise ValueError('Incomplete or changed recording; reopen.')
        h=hashlib.sha256()
        with g.path.open('rb') as f:
            for p in sorted({0,max(0,n//2-2048),max(0,n-4096)}):
                f.seek(p);h.update(f.read(4096))
        parts.append([g.path.name,g.width,ss.st_dev,ss.st_ino,n,ss.st_mtime_ns,ss.st_ctime_ns,h.hexdigest()])
        unit=128;i=0
        while unit<=g.count:
            count=g.count//unit;entries.append((g,i,count,count*g.block_bytes));unit*=8;i+=1
    token=hashlib.sha256(json.dumps(parts,ensure_ascii=True).encode()).digest()
    return token,entries

def transfer(src,destination,n,digest,cb=None):
    copied=0
    while copied<n:
        b=src.read(min(CHUNK,n-copied))
        if not b:raise OSError('short peak cache')
        destination.write(b);digest.update(b);copied+=len(b)
        if cb:cb(copied)

def restore(run,path,token,entries,progress):
    total=sum(e[3] for e in entries)
    try:
        if regular(path).st_size!=len(MAGIC)+64+total:return False
        with path.open('rb') as f:
            if f.read(len(MAGIC)+32)!=MAGIC+token:return False
            digest=hashlib.sha256();done=0
            if progress:progress(0,total)
            for g,i,count,n in entries:
                with g.index(i).open('wb') as dest:
                    transfer(f,dest,n,digest,(lambda k:progress(done+k,total)) if progress else None)
                done+=n
            if f.read(32)!=digest.digest() or f.read(1):return False
        for g,i,count,n in entries:g.levels.append(count)
        return True
    except InterruptedError:raise
    except OSError:return False

def publish(run,path,token,entries,progress,total):
    tmp=None
    try:
        existing=os.path.lexists(path)
        if existing:
            regular(path)
            with path.open('rb') as f:
                if f.read(len(MAGIC))!=MAGIC:return  # never replace an unrelated file
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.fastscope-peak-stage-',delete=False) as out:
            tmp=Path(out.name);out.write(MAGIC+token);h=hashlib.sha256()
            for g,i,count,n in entries:
                with g.index(i).open('rb') as f:transfer(f,out,n,h,(lambda k:progress(total,total)) if progress else None)
            out.write(h.digest());out.flush();os.fsync(out.fileno())
        if snapshot(run)[0]!=token:raise ValueError('Recording changed during index publication.')
        if existing:os.replace(tmp,path)
        elif os.name=='nt':os.rename(tmp,path)  # no-replace on Windows
        else:os.link(tmp,path)  # no-replace on POSIX; another builder may win
        return True
    except InterruptedError:raise
    except FileExistsError:return True  # another complete publisher won; our own private index is valid
    except OSError:return False   # read-only directory, Windows share lock, insufficient space
    finally:
        if tmp is not None:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass

def prepare(run,progress):
    snap=snapshot(run)
    if snap is None:return False
    token,entries=snap;cache=run.path/CACHE
    if token==run._peak_token:return True
    # Never promote unverified live prefixes if data were rewritten before done.
    for g in run._groups:g.levels=[];g.last_overview=None
    if restore(run,cache,token,entries,progress):
        if snapshot(run)[0]!=token:raise ValueError('Recording changed during cache verification.')
        run._peak_token=token;run.peak_cache_status='reused';return True
    total=sum(count*(128*g.stride if i==0 else 8*g.block_bytes) for g,i,count,n in entries)
    done=0
    for g in run._groups:
        with g.path.open('rb') as f:
            def cb(k,t): 
                if progress:progress(done+k,total)
            g.build(f,g.count,cb if progress else None)
            tail=g.count//128*128
            ts=g.rows(f,max(0,tail-1),g.count)[:,0]
            if not np.isfinite(ts).all() or np.any(np.diff(ts)<0):raise ValueError('invalid tail timestamps')
        done+=sum(count*(128*g.stride if i==0 else 8*g.block_bytes) for group,i,count,n in entries if group is g)
    if snapshot(run)[0]!=token:raise ValueError('Recording changed while indexing.')
    run.peak_cache_status='saved' if publish(run,cache,token,entries,progress,total) else 'session'
    run._peak_token=token
    return True

def prepare_prefix(run,progress):
    """Index the frozen vector privately. Growing or newly closed files must
    never cause this job to chase newer rows or publish a partial-run cache."""
    targets=[]
    for g in run._groups:
        todo=0;unit=128;level=0
        while unit<=g.count:
            existing=g.levels[level] if level<len(g.levels) else 0
            todo+=max(0,g.count//unit-existing)*(128*g.stride if level==0 else 8*g.block_bytes)
            unit*=8;level+=1
        targets.append(todo)
    done=0;total=sum(targets)
    if progress:progress(0,total)
    for g,work in zip(run._groups,targets):
        if not g.count:continue
        with g.path.open('rb') as f:
            if work:
                g.build(f,g.count,(lambda n,t:progress(done+n,total)) if progress else None)
            tail=g.count//128*128
            ts=g.rows(f,max(0,tail-1),g.count)[:,0]
            if not np.isfinite(ts).all() or np.any(np.diff(ts)<0):raise ValueError('invalid tail timestamps')
        done+=work
    run.peak_cache_status='snapshot'
    return True
