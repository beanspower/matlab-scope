"""Real menu/calculator path, source provenance, snapshot limits and streaming."""
import os,sys,tempfile,time,unittest,json
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope.data import Run
from fastscope.h22_calculation import calculate_snapshot
Qt=C.Qt

class Test(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def rec(self,n,ts=(0.,.25,.5,.75,1.),done=True):
  p=self.root/n;p.mkdir();t=np.array(ts);np.c_[t,2+t,.5+t].astype('<f8').tofile(p/'g.bin')
  (p/'manifest.json').write_text(json.dumps(dict(version=1,groups=[dict(file='g.bin',names=['V','I'])])))
  if done:(p/'done').touch()
  return str(p)
 def window(self,p,owned=False):
  w=self.w=ScopeWindow([p],owned=owned);self.addCleanup(lambda:(w.close(),self.app.processEvents(),w.executor.shutdown(wait=True)))
  w.resize(1000,700);w.show();self.wait(lambda:w.view_ready);return w
 def wait(self,test):
  timeout=time.monotonic()+9
  while time.monotonic()<timeout:
   self.app.processEvents();QTest.qWait(12)
   if test():return
  self.fail('Timeout: '+self.w.info.toPlainText()+' '+self.w.statusBar().currentMessage()+' '+getattr(self.w,'calc_out',W.QLabel()).text())
 def calc(self,expr,name):
  w=self.w;current=set(w.paths);w.open_calc();w.calc_name.setText(name);w.calc_expr.setText(expr)
  QTest.mouseClick(w.calc_do,Qt.MouseButton.LeftButton)
  self.wait(lambda:len(set(w.paths)-current)>0);return next(iter(set(w.paths)-current))
 def test_real_widget_bounds_grouping_export_and_rerun(self):
  p=self.rec('A',done=False);w=self.window(p,True);w.cursors.setChecked(True);w.cursor=[.25,.5]
  w.plots[0].setXRange(.25,.5,padding=0)
  np.array([[1.25,3.25,1.75]],dtype='<f8').tofile(str(Path(p)/'more.bin'))
  with open(Path(p)/'g.bin','ab') as f:f.write((Path(p)/'more.bin').read_bytes())
  d=self.calc('S1*S2','Power');key=d,'Power'
  self.assertEqual(w.engine.runs[d].bounds(),(0.,1.));self.assertEqual(w.alias[p],'R1');self.assertNotRegex(w.alias[d],r'^R[0-9]+$')
  self.assertEqual(w.tree.topLevelItemCount(),1);leaf=w.tree.items[key]
  self.assertIn('计算',leaf.parent().text(0));self.assertIs(leaf.parent().parent(),w.tree.records[w.tree.generation(p)])
  self.assertIn('R1 · V',leaf.toolTip(0));self.assertIn('S1*S2',leaf.toolTip(0))
  self.wait(lambda:key in w.curves and w.curves[key].xData is not None)
  t,val=w.engine.runs[d].raw('Power',0,1);np.testing.assert_allclose(val,(2+t)*(.5+t))
  self.assertEqual(w.engine.runs[d].nearest('Power',.75)[1],2.75*1.25);self.assertEqual(w.engine.runs[d].stats('Power',0,1)['max'],4.5)
  w.calc_range.setCurrentIndex(1);w.cursor=[.25,.5];short=self.calc('S1+1','Short')
  self.assertEqual(w.engine.runs[short].bounds(),(.25,.5))
  w.calc_range.setCurrentIndex(0)
  q=self.rec('B',ts=(.5,.75,1.,1.25));w.open_run(q);self.wait(lambda:q in w.paths)
  self.assertEqual(w.alias[q],'R2')
  cross=self.calc(w.calc_ids[p,'V']+'+'+w.calc_ids[q,'I'],'Diff')
  self.assertEqual(w.engine.runs[cross].bounds(),(.5,1.));self.assertEqual(w.tree.topLevelItemCount(),2)
  self.assertIn('R1 / R2',w.tree.items[cross,'Diff'].parent().text(0))
  chained=self.calc(w.calc_ids[cross,'Diff']+'+1','plus')
  w.remove_run(q);self.wait(lambda:all(not Path(a).exists() for a in [cross,chained]))
  self.assertIn(d,w.paths);self.assertTrue(Path(q,'g.bin').is_file())
  # A new actual source cannot adopt a previous R1 result.
  new=self.rec('A_next');w.request_switch(new,'1'*32);self.wait(lambda:new in w.paths and d not in w.paths and short not in w.paths)
  self.assertEqual(w.alias[new],'R1');self.wait(lambda:not Path(d).exists());self.assertTrue(Path(p,'g.bin').is_file())
 def test_exact_stream_many_grids_and_aggregate_limit(self):
  p=self.rec('real',ts=np.linspace(0,1,1000003));q=self.rec('other',ts=np.linspace(.05,.99,501))
  with Run(p,snapshot=True) as a,Run(q,snapshot=True) as b:
   src={'S1':(a,'V'),'S2':(b,'I')}
   d=calculate_snapshot('S1*S2',src,None,None,'P','linear',self.root)
   with Run(d) as r:
    lo,hi=r.bounds();self.assertGreaterEqual(lo,.05);self.assertLessEqual(hi,.99)
    for t,y in r.iter_raw('P',lo,hi):np.testing.assert_allclose(y,(2+t)*(.5+t),atol=1e-12)
   same=calculate_snapshot('S1*S2',{'S1':(a,'V'),'S2':(a,'I')},None,None,'P','zoh',self.root)
   with Run(same) as r:self.assertEqual(r.snapshot_counts(),(1000003,));self.assertEqual(r.nearest('P',0)[1],1.)
   self.assertAlmostEqual(calculate_snapshot('avg(S1)',src,None,None,'A','linear',self.root),2.5)
if __name__=='__main__':unittest.main()
