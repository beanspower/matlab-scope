import hashlib,json,sys,tempfile,unittest,os,subprocess
from pathlib import Path
from unittest.mock import patch
import numpy as np
D=Path(__file__).resolve().parents[1];V=D/'template/payload/viewer';sys.path.insert(0,str(V))
from fastscope.data import Run,_Group
from fastscope import peaks
class Peaks(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
  self.names=['ch'+str(i) for i in range(8)];n=160037;rng=np.random.default_rng(12)
  self.y=rng.normal(size=(n,9));self.y[:,0]=np.arange(n)//2/1e5
  self.y[34839,2]=4789.;self.y[128:419,5]=np.nan;self.y[363:888,6]=np.inf
  self.y[11,3]=self.y[12,3]=789.;self.y[:,8]=(np.arange(n)%112>70)
  self.g=self.d/'g.bin';self.y.astype('<f8').tofile(self.g)
  (self.d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':self.names}]}))
  (self.d/'done').touch();self.cache=self.d/peaks.CACHE
 def test_equal_oracle(self):
  with Run(self.d) as r:
   self.assertTrue(r.prepare_index());self.assertEqual(r.peak_cache_status,'saved')
   for a,b,p in [(0,1,1537),(.013333,.656789,622),(.01234,.013,980),(.1,.9,3377),(2,3,100)]:
    batch=r.read_many(self.names,a,b,p);raw=self.y[(self.y[:,0]>=a)&(self.y[:,0]<=b)]
    for i,c in enumerate(self.names):
     x,y=batch[c];xx,yy=r.read(c,a,b,p);np.testing.assert_equal(x,xx);np.testing.assert_equal(y,yy)
     if len(x):
      orig=raw[:,i+1];self.assertEqual(np.nanmin(y[np.isfinite(y)]),min(orig[np.isfinite(orig)]));self.assertEqual(np.nanmax(y[np.isfinite(y)]),max(orig[np.isfinite(orig)]))
 def test_cursor_exact(self):
  with Run(self.d) as r:
   for t in (-1.,0.,.000115,.12345,1.2):
    actual=r.nearest_many(self.names,t)
    for c in self.names:np.testing.assert_equal(actual[c],r.nearest(c,t))
 def test_reuse_invalid_changed(self):
  with Run(self.d) as r:r.prepare_index()
  with patch.object(_Group,'build',side_effect=AssertionError('unexpected rebuild')),Run(self.d) as r:
   r.prepare_index();self.assertEqual(r.peak_cache_status,'reused')
  with self.cache.open('r+b') as f:f.seek(-39,2);v=f.read(1);f.seek(-1,1);f.write(bytes([v[0]^1]))
  with Run(self.d) as r:r.prepare_index();self.assertEqual(r.peak_cache_status,'saved')
  self.y[1000,1]=1e6;self.y.tofile(self.g)
  with Run(self.d) as r:
   r.prepare_index();self.assertEqual(r.peak_cache_status,'saved');self.assertEqual(max(r.read_many(['ch0'],0,1,500)['ch0'][1]),1e6)
 def test_unrelated_readonly_live_cancel(self):
  self.cache.write_bytes(b'my file')
  with Run(self.d) as r:r.prepare_index();self.assertEqual(r.peak_cache_status,'session')
  self.assertEqual(self.cache.read_bytes(),b'my file');self.cache.unlink()
  with patch.object(peaks.tempfile,'NamedTemporaryFile',side_effect=PermissionError),Run(self.d) as r:r.prepare_index();self.assertEqual(r.peak_cache_status,'session')
  with Run(self.d) as r:
   def cancel(k,n):
    if k:raise InterruptedError('cancel')
   with self.assertRaises(InterruptedError):r.prepare_index(cancel)
  self.assertFalse(self.cache.exists());(self.d/'done').unlink()
  with Run(self.d) as r:self.assertFalse(r.prepare_index());self.assertFalse(self.cache.exists())
 def test_exact_processed_bytes_and_archive(self):
  from fastscope.archive import save_record
  with Run(self.d) as r:
   r.prepare_index();g=r._groups[0];reads=[];read=g.cache_rows
   def log(l,a,b):
    v=read(l,a,b);reads.append((l,a,b));return v
   with patch.object(g,'cache_rows',log):
    r.read_many(self.names,0,1,1000)
   self.assertEqual(len(reads),len(set(reads)))
  with tempfile.TemporaryDirectory() as dst:
   arch=save_record(self.d,Path(dst)/'copy')
   self.assertFalse((arch/peaks.CACHE).exists())
   with Run(arch) as r:self.assertTrue(r.prepare_index());self.assertEqual(r.peak_cache_status,'saved')
 def test_process_race(self):
  before=hashlib.sha256(self.g.read_bytes()).digest()
  prog='from fastscope.data import Run;import sys; r=Run(sys.argv[1]);r.prepare_index();r.close()'
  env=dict(os.environ,PYTHONPATH=str(V));procs=[subprocess.Popen([sys.executable,'-B','-c',prog,str(self.d)],env=env) for i in range(3)]
  self.assertTrue(all(p.wait(timeout=60)==0 for p in procs))
  self.assertEqual(before,hashlib.sha256(self.g.read_bytes()).digest())
  with Run(self.d) as r:r.prepare_index();self.assertEqual(r.peak_cache_status,'reused')
if __name__=='__main__':unittest.main()
