"""Qt H18: real actions, sparse drawn segments, empty ranges and clipboard pixels."""
import os,json,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
class Test(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):
  s.t=tempfile.TemporaryDirectory();s.p=Path(s.t.name);s.path=str(s.p);s.w=ScopeWindow();s.w.show()
  (s.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'a','names':['A','D']},{'file':'b','names':['S']}]}));np.array([[0,0,1],[10,100,0]],'<f8').tofile(s.p/'a');np.array([[5,7]],'<f8').tofile(s.p/'b')
  s.w.open_run(s.p);s.wait(lambda:s.w.view_ready);s.w.graphics.setFocus();s.app.processEvents()
 def tearDown(s):s.w.close();s.app.processEvents();s.w.executor.shutdown();s.w.stats_executor.shutdown();s.t.cleanup()
 def wait(s,f):
  end=time.monotonic()+10
  while time.monotonic()<end:
   s.app.processEvents();QTest.qWait(20)
   if f():return
  s.fail(s.w.info.toPlainText()+' '+s.w.stage)
 def test_interval(s):
  w=s.w;a=s.path,'A';d=s.path,'D';k=s.path,'S'
  w.plots[0].setXRange(4,6,padding=0)
  s.wait(lambda:list(w.curves[a].xData)==[4,6]);np.testing.assert_allclose(w.curves[a].yData,[40,60]);np.testing.assert_allclose(w.curves[d].yData,[1,1,1]);s.assertEqual(w.curves[k].opts['symbol'],'o')
  for p in w.plots:p.setYRange(300,400,padding=0)
  QTest.keyClick(w.graphics,C.Qt.Key_V);s.wait(lambda:w.plots[0].viewRange()[1][0]<41)
  np.testing.assert_allclose(w.plots[0].viewRange()[1],[39,61]);np.testing.assert_allclose(w.plots[1].viewRange()[1],[.95,1.05]);s.assertEqual(len(w.engine.runs[s.path].raw('A',4,6)[0]),0)
  w.plots[0].setXRange(11,12,padding=0);s.wait(lambda:'超出当前快照' in w.stage);s.assertFalse(w.follow.isChecked());s.assertFalse(w.curves[a].getData()[0] is not None and len(w.curves[a].getData()[0]))
  QTest.keyClick(w.graphics,C.Qt.Key_F);s.wait(lambda:w._xlim()==(0,10));s.assertNotIn('超出当前快照',w.stage)
 def test_context_mixed_and_group(s):
  w=s.w;t=w.tree;leaves=[t.items[s.path,k] for k in ('A','D','S')];t.click_item(leaves[0],1);t.clearSelection();leaves[0].setSelected(True);leaves[1].setSelected(True)
  def act(it,expected):
   seen=[]
   def trigger(menu,*args):
    actions=[a for a in menu.actions() if a.text() in ('显示','隐藏','显示 / 隐藏','显示选中通道','隐藏选中通道')];seen.extend(a.text() for a in actions);actions[0].trigger()
   def click():
    menu=W.QApplication.activePopupWidget()
    if isinstance(menu,W.QMenu):
     try:trigger(menu)
     finally:menu.close()
   C.QTimer.singleShot(60,click);t.context(t.visualItemRect(it).center())
   s.assertEqual(seen,[expected])
  act(leaves[1],'隐藏');s.assertEqual([t.is_on(it) for it in leaves],[False,False,True]);act(leaves[1],'显示');s.assertTrue(all(t.is_on(it) for it in leaves))
  act(t.nodes[s.path],'隐藏');s.assertFalse(any(t.is_on(it) for it in leaves))
 def test_repeat_copy_center_fade(s):
  w=s.w;QTest.qWait(200);p=w.plots[0];vp,rect=w.capture_rect(p);base=vp.grab().toImage();focus=s.app.focusWidget();w.copy_plot(p)
  s.assertEqual(s.app.clipboard().image(),base);s.assertTrue(w.copy_toast.isVisible());s.assertLessEqual((rect.center()-w.copy_toast.geometry().center()).manhattanLength(),2)
  s.assertIs(s.app.focusWidget(),focus);w.copy_plot(p);s.assertEqual(s.app.clipboard().image(),base);QTest.qWait(1000)
  s.assertGreater(w.copy_toast.graphicsEffect().opacity(),0);s.assertLess(w.copy_toast.graphicsEffect().opacity(),1);s.wait(lambda:not w.copy_toast.isVisible())
  w.mode.setCurrentIndex(3);QTest.qWait(130);fp=w.windows[0].getPlotItem();parent,_=w.capture_rect(fp);w.copy_plot(fp);s.assertIs(w.copy_toast.parentWidget(),parent)
