"""Real Qt calculator: frozen >1M snapshot, nested passes, cancellation and retry."""
import errno,json,os,shutil,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtCore, QtWidgets as W
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope.h25_calc_ui import Ticket
from fastscope import h22_calculation as calc
QT=QtCore.Qt

class Test(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
  td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=Path(td.name);self.w=None
 def window(self,n=101):
  p=self.root/'scope';p.mkdir();t=np.linspace(0,1,n)
  np.c_[t,t,1+t].astype('<f8').tofile(p/'g.bin')
  (p/'manifest.json').write_text(json.dumps(dict(version=1,groups=[dict(file='g.bin',names=['A','B'])])))
  (p/'done').touch()
  w=self.w=ScopeWindow([str(p)]);self.addCleanup(lambda:(w.close(),self.app.processEvents(),w.executor.shutdown(wait=True)))
  w.resize(1000,700);w.show();self.wait(lambda:w.view_ready)
  w.open_calc();self.pnl=w.calc_panel
  return w
 def wait(self,check):
  deadline=time.monotonic()+17
  while time.monotonic()<deadline:
   self.app.processEvents();QTest.qWait(8)
   if check():return
  self.fail('Timeout: '+self.w.statusBar().currentMessage()+' '+getattr(self.w,'calc_out',W.QLabel()).text())
 def click(self,control):QTest.mouseClick(control,QT.MouseButton.LeftButton)
 def start(self,expr,name='new'):
  self.w.calc_expr.setText(expr);self.w.calc_name.setText(name);self.click(self.w.calc_do)
 def test_large_nested_real_progress(self):
  w=self.window(1000103);p=self.pnl;report=Ticket.report;gate=threading.Event();events=[];self.addCleanup(gate.set)
  def observe(t,d,n,label):
   report(t,d,n,label);events.append((label,d,n))
   if 0<d<n and not gate.is_set():gate.wait(4)
  with patch.object(Ticket,'report',observe):
   self.start('avg(S1-rms(S2))')
   self.wait(lambda:p.bar.isVisible() and p.bar.maximum()>0 and ' / ' in p.phase.text() and p.bar.value()>0)
   self.assertIn('已用',p.phase.text());self.assertFalse(w.calc_do.isEnabled());self.assertTrue(p.stop.isEnabled());gate.set()
   self.wait(lambda:w.calc_do.isEnabled())
  self.assertIn(' = ',w.calc_out.text());self.assertAlmostEqual(float(w.calc_out.text().split(' = ')[-1]),.5-np.sqrt(7/3),places=6)
  self.assertGreaterEqual(len({a for a,b,c in events}),2);self.assertTrue(any(c>1000000 for a,b,c in events))
  self.assertFalse(p.recovery.isVisible());self.assertEqual(len(w.paths),1)
 def test_mid_pass_and_late_cancel_no_partial(self):
  w=self.window(1000103);p=self.pnl
  report=Ticket.report;gate=threading.Event();seen=threading.Event()
  def pause(t,d,n,label):
   report(t,d,n,label)
   if d>0 and not seen.is_set():seen.set();gate.wait(5)
  with patch.object(Ticket,'report',pause):
   self.start('S1+avg(S2)');self.wait(seen.is_set);self.click(p.stop);gate.set()
   self.wait(lambda:w.calc_do.isEnabled())
  self.assertIn('取消',w.calc_out.text());self.assertEqual(len(w.paths),1)
  tmp=Path(w.engine.calc_tmp.name);self.assertEqual(list(tmp.iterdir()),[])
  original=calc.calculate_snapshot;done=threading.Event();release=threading.Event()
  def complete(*a,**kw):
   result=original(*a,**kw);done.set();release.wait(5);return result
  with patch.object(calc,'calculate_snapshot',side_effect=complete):
   self.start('S2+1');self.wait(done.is_set);self.click(p.stop);release.set();self.wait(lambda:w.calc_do.isEnabled())
   self.wait(lambda:not list(tmp.iterdir()))
  self.assertEqual(len(w.paths),1);self.assertEqual(len(w.calc_meta),0)
 def test_memory_view_disk_cursor_retry_and_dismiss(self):
  w=self.window();p=self.pnl;w.cursors.setChecked(True)
  w.plots[0].setXRange(.2,.6,padding=0);w.cursor=[.3,.4]
  for fault,idx,wanted in [(MemoryError('injected memory'),2,.4),(OSError(errno.ENOSPC,'injected disk full'),1,.35)]:
   with patch.object(calc,'calculate_snapshot',side_effect=fault):
    self.start('avg(S1)');self.wait(p.recovery.isVisible)
   self.assertTrue(p.actions[idx].isEnabled());self.assertIn('没有添加部分结果',w.calc_out.text())
   self.click(p.actions[idx]);self.wait(lambda:w.calc_do.isEnabled() and ' = ' in w.calc_out.text())
   # Endpoint inclusion depends on FP grid roundoff.
   self.assertAlmostEqual(float(w.calc_out.text().split(' = ')[-1]),wanted,delta=.006)
  w.cursors.setChecked(False)
  with patch.object(calc,'calculate_snapshot',side_effect=MemoryError()):
   self.start('S2+1');self.wait(p.recovery.isVisible)
  self.assertFalse(p.actions[1].isEnabled());self.click(p.dismiss);self.assertFalse(p.recovery.isVisible())
  self.assertEqual(len(w.paths),1);self.assertEqual(w.calc_range.currentIndex(),0)
 def test_invalid_formula_is_not_a_resource_failure(self):
  w=self.window();self.start('1/(S1-S1)');self.wait(lambda:w.calc_do.isEnabled())
  self.assertFalse(self.pnl.recovery.isVisible());self.assertEqual(len(w.paths),1)
if __name__=='__main__':unittest.main()
