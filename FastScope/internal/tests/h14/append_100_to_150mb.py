"""100→150 MB while the initial private index is being built, using real files."""
from pathlib import Path
import json,sys,tempfile,time
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'template/payload/viewer'))
from fastscope.data import Run
from fastscope.peaks import CACHE
def main():
    with tempfile.TemporaryDirectory() as td:
        d=Path(td);g=d/'g.bin';chs=['v'+str(i) for i in range(64)]
        (d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':chs}]}))
        n=192308;m=288462;stride=520
        def add(start,end):
            with g.open('ab') as f:
                for a in range(start,end,4096):
                    t=np.arange(a,min(a+4096,end));rows=np.empty((len(t),65),dtype='<f8')
                    rows[:,0]=t;rows[:,1:]=np.sin(t[:,None]/128+np.arange(64))
                    rows[t==n-120,1]=500;rows[t==m-17,1]=2000;rows.tofile(f)
        add(0,n)
        with Run(d,snapshot=True) as r:
            appended=False;before=time.perf_counter()
            def writer(k,total):
                nonlocal appended
                if k and not appended:add(n,m);appended=True
            r.prepare_index(writer);total=time.perf_counter()-before
            assert appended and r.snapshot_counts()==(n,) and not (d/CACHE).exists()
            assert r.nearest('v0',m)[0]==n-1
            assert max(r.read_many(chs,0,m,512)['v0'][1])==500
            assert r.refresh_snapshot()
            r.prepare_index();assert max(r.read_many(chs,0,m,512)['v0'][1])==2000
            (d/'done').touch()
            assert not r.snapshot_complete();assert r.refresh_snapshot() and r.snapshot_complete()
            r.prepare_index();assert (d/CACHE).is_file()
            print('PASS 64 channels; initial %d bytes; writer reached %d bytes; initial max=500, advance max=2000. Initial build incl synchronous appender %.3fs.'%(n*stride,m*stride,total))
if __name__=='__main__':main()
