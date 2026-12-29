"""A real append racing indexing, read APIs, and final marker (no mock writer)."""
import json,sys,tempfile,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
from fastscope.data import Run
from fastscope.peaks import CACHE
from fastscope import calculator,analysis,interval
class Snapshot(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name)
  (self.p/'manifest.json').write_text(json.dumps(dict(version=1,groups=[
      dict(file='a',names=['v','g']),dict(file='b',names=['i'])])))
  self.a=self.p/'a';self.b=self.p/'b';self.n=8192;t=np.arange(self.n)/8192
  self.y=np.c_[t,np.sin(2*np.pi*1000*t),t>.5].astype('<f8')
  self.y.tofile(self.a);np.c_[t[:117],t[:117]].astype('<f8').tofile(self.b)
 def test_growth_during_build_all_consumers(self):
  with Run(self.p,snapshot=True) as r:
   self.assertFalse(r.snapshot_complete());self.assertEqual(r.snapshot_counts(),(8192,117))
   progress=[]
   def append(k,n):
    if not progress:
     with self.a.open('ab') as f:np.array([[1.,10000,0],[1.01,9999,1]],'<f8').tofile(f)
     with self.b.open('ab') as f:np.array([[.1,123]],'<f8').tofile(f)
     (self.p/'done').touch()
    progress.append((k,n))
   self.assertTrue(r.prepare_index(append));self.assertEqual(progress[-1][0],progress[-1][1])
   self.assertFalse((self.p/CACHE).exists());self.assertFalse(r.refresh());self.assertFalse(r.snapshot_complete())
   self.assertEqual(r.bounds(),(0,(8192-1)/8192));self.assertEqual(r.snapshot_counts(),(8192,117))
   self.assertEqual(r.nearest_many(['v','i'],50)['v'],r.nearest('v',50));self.assertLess(r.nearest('v',50)[1],1.1)
   self.assertEqual(r.stats('v',0,2)['total_count'],8192)
   for c in ['v','i','g']:
    for a,b in zip(r.read_many(['v','i','g'],0,2,500)[c],r.read(c,0,2,500)):np.testing.assert_equal(a,b)
   self.assertLessEqual(np.max(r.read_many(['v'],0,2,100)['v'][1]),1)
   t,y=r.raw('v',0,2);self.assertEqual(len(y),8192);f,amp,_=analysis.spectrum(t,y);self.assertEqual(f[amp.argmax()],1000)
   self.assertEqual(analysis.write_csv(self.p/'sig.csv',r.iter_raw('v',0,2),'v'),8192)
   self.assertAlmostEqual(calculator.calculate(r,'max(S1)',{'S1':'v'},0,2),1)
   self.assertAlmostEqual(interval.measure(r,'v',0,2)['max'],1)
   with Run(self.p,snapshot=r.snapshot_counts()) as isolated:
    self.assertFalse(isolated.snapshot_complete());self.assertEqual(len(isolated.raw('i',0,2)[0]),117)
    isolated.prepare_index();self.assertFalse((self.p/CACHE).exists())
   old=r.snapshot_counts();self.assertTrue(r.refresh_snapshot());self.assertTrue(r.snapshot_complete())
   self.assertTrue(r.prepare_index());self.assertTrue((self.p/CACHE).exists());self.assertEqual(r.stats('v',0,2)['max'],10000)
   self.assertTrue(r.set_snapshot(old));self.assertFalse(r.snapshot_complete());r.prepare_index();self.assertLessEqual(r.stats('v',0,2)['max'],1)
  with Run(self.p,snapshot=True) as r:r.prepare_index();self.assertEqual(r.peak_cache_status,'reused')
 def test_zero_partial_then_advance(self):
  self.a.write_bytes(b'');self.b.unlink()
  with Run(self.p,snapshot=True) as r:
   self.assertEqual(r.snapshot_counts(),(0,0));r.prepare_index();self.assertIsNone(r.bounds())
   row=self.y[:2].tobytes();self.a.write_bytes(row[:23])
   self.assertFalse(r.refresh_snapshot());self.assertEqual(r.snapshot_counts(),(0,0))
   with self.a.open('ab') as f:f.write(row[23:25])
   self.assertTrue(r.refresh_snapshot());self.assertEqual(r.snapshot_counts(),(1,0))
   with self.a.open('ab') as f:f.write(row[25:])
   self.assertEqual(len(r.raw('v',0,2)[0]),1);self.assertTrue(r.refresh_snapshot())
   self.assertEqual(r.snapshot_counts(),(2,0))
   with self.assertRaises(ValueError):r.set_snapshot((3,0))
 def test_live_index_incremental(self):
  with Run(self.p,snapshot=True) as r:
   p=[];r.prepare_index(lambda k,n:p.append((k,n)));initial=p[-1][1]
   with self.a.open('ab') as f:
    part=self.y[:500].copy();part[:,0]+=1;part.tofile(f)
   r.refresh_snapshot();p=[];r.prepare_index(lambda k,n:p.append((k,n)));self.assertLess(p[-1][1],initial//8)
   self.assertFalse((self.p/CACHE).exists())
if __name__=='__main__':unittest.main()
