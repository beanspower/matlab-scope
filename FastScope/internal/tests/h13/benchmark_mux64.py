from pathlib import Path
import time,tempfile,json,sys,numpy as np
sys.path.insert(0,str((Path(__file__).resolve().parents[2]/'template/payload/viewer')))
from fastscope.data import Run
from fastscope import peaks
clock=time.perf_counter;w=64;n=1000000
with tempfile.TemporaryDirectory() as td:
 d=Path(td);names=[str(i) for i in range(w)];g=d/'g.bin'
 with g.open('wb') as f:
  for a in range(0,n,16384):
   k=np.arange(a,min(a+16384,n));r=np.empty((len(k),w+1));r[:,0]=k*1e-6;r[:,1:]=np.sin(k[:,None]*.009+np.arange(w));r[k==12345,1]=8;r.tofile(f)
 (d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':g.name,'names':names}]}));(d/'done').touch()
 for i in range(3):
  (d/peaks.CACHE).unlink(missing_ok=True)
  for mode in ('cold','reopen'):
   t=clock()
   with Run(d) as r:
    r.prepare_index();p=clock();xy=r.read_many(names,0,1,2000);v=clock();q=r.read_many(names,.02,.93,2000);pan=clock()
    assert max(xy['0'][1])==8
    if i==0 and mode=='reopen':
     for c in names:
      oracle=r.read(c,.02,.93,max_points=2000)
      for item,ref in zip(q[c],oracle):np.testing.assert_array_equal(item,ref)
     ca=r.nearest_many(names,.123456)
     for c in names:np.testing.assert_equal(ca[c],r.nearest(c,.123456))
    print(i,mode,r.peak_cache_status,'prep ms',round(1000*(p-t),2),'view',round(1000*(v-p),2),'pan',round(1000*(pan-v),2),'idx',(d/peaks.CACHE).stat().st_size,flush=True)
