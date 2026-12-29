import json,sys,tempfile,unittest
from pathlib import Path
import numpy as np
from unittest.mock import patch
V=Path(__file__).resolve().parents[1]/'template/payload/viewer';sys.path.insert(0,str(V))
from fastscope.data import Run,_Group
class Display(unittest.TestCase):
 def runfile(self,x,y,done=False):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);p=Path(t.name);names=['a','b'];v=np.column_stack([x,y,y]);v.astype('<f8').tofile(p/'g.bin')
  (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':names}]}))
  if done:(p/'done').touch()
  r=Run(p,snapshot=True);self.addCleanup(r.close);return p,r
 def test_sparse(self):
  p,r=self.runfile([.20,.25,.30],[2,3,8]);m={'a':'linear','b':'zoh'}
  for lo,hi,xx,ya,yb,interior in [(.22,.24,[.22,.24],[2.4,2.8],[2,2],0),(.22,.26,[.22,.25,.26],[2.4,3,4],[2,3,3],1),(-1,.20,[.20],[2],[2],1),(.19,.21,[.20,.21],[2,2.2],[2,2],1)]:
   e={};out=r.read_display_many(m,lo,hi,modes=m,edges=e);np.testing.assert_allclose(out['a'],[xx,ya]);np.testing.assert_allclose(out['b'],[xx,yb]);self.assertEqual(len(xx)-sum(e['a'][:2]),interior);self.assertEqual(len(r.raw('b',lo,hi)[0]),interior)
  with (p/'g.bin').open('ab') as f:np.array([.4,9,9],dtype='<f8').tofile(f)
  for lo,hi in [(.31,.39),(.1,.19)]:self.assertEqual(r.read_display_many(m,lo,hi,modes=m)['a'][0].size,0)
  self.assertEqual(r.raw('a',.21,.24)[0].size,0);self.assertEqual(r.nearest('a',.22),(.20,2))
 def test_duplicate_gaps_single(self):
  p,r=self.runfile([0,1,1,2,3],[0,4,7,np.nan,3]);d=r.read_display_many(['a','b'],.5,1.5,modes={'a':'linear','b':'zoh'})
  np.testing.assert_allclose(d['a'][0],[.5,1,1,1.5]);np.testing.assert_allclose(d['a'][1],[2,4,7,np.nan]);np.testing.assert_allclose(d['b'][1],[0,4,7,7])
  self.assertTrue(np.isnan(r.read_display_many(['a'],2.1,2.3,modes={'a':'linear'})['a'][1]).all())
  p,r=self.runfile([2.],[9]);edges={};np.testing.assert_equal(r.read_display_many(['a'],1.,3.,edges=edges)['a'],([2.],[9.]));self.assertEqual(edges['a'][:2],(0,0))
 def test_indexed(self):
  x=np.arange(180000)/100.;y=np.sin(x);y[105810]=900.;p,r=self.runfile(x,y,True);r.prepare_index();lo,hi=3.251,1671.12;e={};m={'a':'linear','b':'linear'};out=r.read_display_many(m,lo,hi,180,modes=m,edges=e)
  raw=r.read_many(m,lo,hi,180)
  for ch,(xx,yy) in out.items():
   l,h,mode=e[ch];np.testing.assert_array_equal(yy[l:len(yy)-h],raw[ch][1]);self.assertEqual(yy.max(),900);self.assertLessEqual(len(xx),182)
if __name__=='__main__':unittest.main()
