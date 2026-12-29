"""Auto-label fix and real component curves from flattened captures, with owner preview."""
import os,sys,json,uuid,time,tempfile,unittest,threading,csv
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow,interval_job
class Naming(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=QApplication.instance() or QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):s.tmp=tempfile.TemporaryDirectory();s.dir=Path(s.tmp.name);s.ws=[]
 def tearDown(s):
  for w in s.ws:w.close();s.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True)
  s.tmp.cleanup()
 def mk(s,stem,groups):
  p=s.dir/stem;p.mkdir();rid=str(uuid.uuid4());(p/'manifest.json').write_text(json.dumps(dict(version=1,run_id=rid,groups=groups)))
  t=np.arange(10.)
  for g in groups:np.column_stack([t]+[t+i for i in range(len(g['names']))]).astype('<f8').tofile(p/g['file'])
  (p/'layout.enabled').touch();return str(p),rid
 def wait(s,fn):
  end=time.monotonic()+10
  while time.monotonic()<end:
   s.app.processEvents();QTest.qWait(15)
   if fn():return
  s.fail('no frame: '+str([w.stage for w in s.ws]))
 def window(s,p=None,owned=True):
  w=ScopeWindow([p] if p else [],owned=owned,ports=1,history=not owned);s.ws.append(w);w.show_owned()
  if p:s.wait(lambda:w.view_ready)
  return w
 def labels(s,w):return [w.tree.items[k].text(0) for k in w.keys]
 def test_before_run_and_open_during_live(s):
  p,r=s.mk('good',[dict(file='g',names=['GH','GL'],displayNames=['GH','GL'],connected=True)])
  w=s.window();w.configure_preview(dict(ports=[['未命名信号 (P1)']]))
  s.assertEqual(len(w.preview.items),1);s.assertFalse(w.keys);w.request_switch(p,'-');s.wait(lambda:w.view_ready)
  s.assertEqual(s.labels(w),['GH','GL']);s.assertFalse(w.preview.items)
  direct=s.window(p);s.assertEqual(s.labels(direct),['GH','GL'])
  direct.configure_preview(dict(ports=[['未命名信号 (P1)']],capture=dict(run_id=r,unchanged=[True])))
  s.assertEqual(s.labels(direct),['GH','GL']);s.assertFalse(direct.preview.items)
 def test_legacy_placeholder_layout_and_alias(s):
  p,r=s.mk('good',[dict(file='g',names=['GH','GL'],displayNames=['GH','GL'],connected=True)])
  w=s.window(p);d=w.layout_data();d.pop('captured_slots');d['records'][0]['GH'][2]='未命名信号 (P1)';d['records'][0]['GL'][2]='custom: 未命名信号 (P1)'
  w.apply_layout(d);s.assertEqual(s.labels(w),['GH','custom: 未命名信号 (P1)'])
 def test_old_capture_repair_only_attested_known_exact_width(s):
  p,r=s.mk('old',[dict(file='g',names=['sourceblock','other'],displayNames=['未命名信号 (P1)']*2,connected=True)])
  w=s.window(p);s.assertEqual(s.labels(w),['未命名信号 (P1)']*2)
  w.configure_preview(dict(ports=[['GH']],capture=dict(run_id=r,unchanged=[True])))
  s.assertEqual(s.labels(w),['未命名信号 (P1)']*2)
  w.configure_preview(dict(ports=[['GH','GL']],capture=dict(run_id=r,unchanged=[True])))
  s.assertEqual(s.labels(w),['GH','GL']);s.assertEqual(w.keys,[(p,'sourceblock'),(p,'other')])
  h=s.window(p,owned=False);s.assertEqual(s.labels(h),['sourceblock','other'])
  w.configure_preview(dict(ports=[['other','rewire']],capture=dict(run_id=r,unchanged=[False])));s.assertFalse(w.keys)
 def test_complex_matrix_as_exact_real_channels(s):
  labels=['v[%d].%s'%(i,k) for i in range(1,5) for k in ('Re','Im')]
  p,r=s.mk('matrix',[dict(file='g',names=labels,displayNames=labels,connected=True,shape=[2,2],complex=True,dtype='single')])
  w=s.window(p);w.configure_preview(dict(ports=[['v']],capture=dict(run_id=r,unchanged=[True])))
  s.assertEqual(s.labels(w),labels);s.assertEqual(len(w.curves),8);s.assertFalse(w.preview.items)
  s.assertIn('2×2',w.tree.items[p,labels[0]].toolTip(0));s.assertIn('复数',w.tree.items[p,labels[0]].toolTip(0))
  t,v=w.engine.runs[p].raw(labels[3],0,9);np.testing.assert_array_equal(v,t+3)
  k=(p,labels[3]);stat=interval_job([k],0,9,None,{k:'linear'},threading.Event(),dict(w.counts))[0][2];s.assertEqual(stat['minimum'] if 'minimum' in stat else stat['min'],3)
  f,a,rs,n=w.engine.analyze('fft',k,0,9);s.assertEqual(n,10);s.assertGreater(len(a),1)
  out=s.dir/'component.csv';w.engine.analyze('csv',k,0,9,option=str(out))
  with out.open(encoding='utf-8-sig') as src:table=list(csv.reader(src))
  np.testing.assert_array_equal(np.array([row[:2] for row in table[1:]],dtype=float),np.column_stack((t,v)))
  w.tree.items[k].setText(0,'custom component')
  w.configure_preview(dict(ports=[['v']],capture=dict(run_id=r,unchanged=[False])))
  s.assertEqual(len(w.curves),0);s.assertEqual(len(w.preview.items),1)
  other,r2=s.mk('newmatrix',[dict(file='g',names=labels,displayNames=labels,connected=True,shape=[2,2],complex=True,dtype='single')])
  w.request_switch(other,'-');s.wait(lambda:other in w.paths and w.view_ready)
  s.assertEqual(s.labels(w),labels);s.assertNotIn('custom component',s.labels(w))
 def test_precision_metadata_wide_fixedpoint(s):
  p,r=s.mk('fixed',[dict(file='g',names=['fp'],displayNames=['fp'],connected=True,dtype='fixed-point',precision='binary64-rounded')])
  w=s.window(p);s.assertIn('binary64',w.tree.items[p,'fp'].toolTip(0));s.assertIn('非位精确原码',w.tree.items[p,'fp'].toolTip(0))
