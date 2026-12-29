"""H22: window keyboard context, interval settings, explicit record removal, peer picker."""
import json,os,sys,tempfile,time,unittest,uuid
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
from fastscope import gui,h21_sync as sx
Qt=C.Qt
class Controls(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def setUp(s):s.t=tempfile.TemporaryDirectory();s.ws=[]
 def tearDown(s):
  for w in reversed(s.ws):
   w.close();s.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True)
  s.t.cleanup()
 def mk(s,n,owned=False,token=None):
  p=Path(s.t.name)/n;p.mkdir();(p/'done').touch();(p/'layout.enabled').touch()
  (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['A','B']}]}))
  t=np.linspace(0,1,257);np.column_stack((t,t*10,t**2)).astype('<f8').tofile(p/'g.bin')
  w=gui.ScopeWindow([str(p)],owned=owned,token=token,owner_title=(n,'m','m/'+n));s.ws.append(w);w.show();w.activateWindow();s.wait(lambda:w.view_ready and w.curves[str(p),'A'].xData is not None);return w,str(p)
 def wait(s,p):
  end=time.monotonic()+8
  while time.monotonic()<end:
   s.app.processEvents();QTest.qWait(10)
   if p():return
  s.fail('timeout '+str([(w.stage,w.statusBar().currentMessage()) for w in s.ws]))
 def test_window_shortcuts_and_clipboard(s):
  w,p=s.mk('one');w.tree.setFocus();s.app.processEvents();clip=s.app.clipboard();clip.clear()
  QTest.keyClick(w.tree,Qt.Key_C,Qt.ControlModifier);s.assertFalse(clip.image().isNull());s.assertEqual(clip.image().width(),w.scroll.viewport().width())
  labels='|'.join(a.text() for m in w.menuBar().actions() for a in m.menu().actions())
  for v in ('统计列与阈值','保存布局','读取布局'):s.assertNotIn(v,labels)
  for v in ('Delete','F5','\tH'):s.assertIn(v,labels)
  s.assertEqual(w.sync.text(),'同步时间轴');s.assertFalse(w.stage_label.isVisible())
  s.assertFalse(any('点眼睛显隐' in a.text() for a in w.findChildren(W.QLabel)))
  s.assertTrue(w.tree.items[p,'A'].toolTip(1));s.assertNotIn('保存布局',str([a.text() for a in w.plots[0].getViewBox().menu.actions()]))
  w.plots[0].setXRange(.2,.4,padding=0);w.plots[0].setYRange(-20,30,padding=0)
  QTest.keyClick(w.tree,Qt.Key_H);s.wait(lambda:not w.fit_pending and np.allclose(w._xlim(),[0,1]));s.assertTrue(np.allclose(w.plots[0].viewRange()[1],[-20,30]))
  for flag in (False,True):
   w.follow.setChecked(flag);n=w.refresh_serial;QTest.keyClick(w.tree,Qt.Key_F5);s.assertEqual(w.refresh_serial,n+1);s.assertEqual(w.follow.isChecked(),flag)
  w.cursors.setChecked(True);s.wait(lambda:w.points.rowCount()>0);w.points.setFocus();w.points.setCurrentCell(0,0);clip.clear()
  QTest.keyClick(w.points,Qt.Key_C,Qt.ControlModifier);s.assertTrue(clip.image().isNull());s.assertTrue(clip.text())
  w.tree.setFocus();w.table.setCurrentCell(0,0);w.table.editItem(w.table.item(0,0));s.wait(lambda:isinstance(s.app.focusWidget(),W.QLineEdit))
  edit=s.app.focusWidget();edit.selectAll();QTest.keyClick(edit,Qt.Key_C,Qt.ControlModifier);s.assertEqual(clip.text(),'A');QTest.keyClick(edit,Qt.Key_Escape)
 def test_interval_inline(s):
  w,p=s.mk('settings');w.measure();s.wait(lambda:w.stats_table.rowCount()==2 and not w.stats_bar.isVisible())
  QTest.mouseClick(w.stats_options_toggle,Qt.LeftButton);s.assertTrue(w.stats_threshold_edit.isVisible())
  for k in ('threshold','rms'):
   b=w.stats_columns_boxes[k];QTest.mouseClick(b,Qt.LeftButton,pos=C.QPoint(7,b.height()//2))
  lev=w.stats_threshold_edit;lev.setFocus();QTest.keyClicks(lev,'0.75')
  def idx():return [w.stats_table.horizontalHeaderItem(n).text() for n in range(w.stats_table.columnCount())]
  s.wait(lambda:w.threshold==.75 and '实际阈值' in idx() and w.stats_table.item(0,idx().index('实际阈值')).text()=='0.75')
  s.assertTrue(w.stats_dialog.isVisible());s.assertIsNone(s.app.activeModalWidget())
  s.wait(lambda:w.stats_future is None and not w.stats_bar.isVisible())
  s.assertEqual(json.loads((Path(p)/'layout.current.json').read_text())['threshold'],.75)
 def test_remove_exactly_selected(s):
  w,p=s.mk('owner',True);q=Path(s.t.name)/'comparison';q.mkdir()
  for f in ('manifest.json','g.bin','done'):(q/f).write_bytes((Path(p)/f).read_bytes())
  q=str(q);w.open_run(q);s.wait(lambda:q in w.paths and len(w.tree.nodes)==2)
  def delete(it):
   w.tree.clearSelection();w.tree.setCurrentItem(it);w.tree.setFocus();QTest.keyClick(w.tree,Qt.Key_Delete);s.app.processEvents()
  delete(w.tree.items[q,'A']);s.assertIn(q,w.paths)
  delete(w.tree.nodes[p]);s.assertIn(p,w.paths)
  delete(w.tree.records[w.tree.generation(q)]);s.assertNotIn(q,w.paths);s.assertIn(p,w.paths);s.assertTrue((Path(q)/'g.bin').exists())
 def test_no_implicit_sync_default_and_remember(s):
  tok=uuid.uuid4().hex;w,_=s.mk('A',True,tok);b,_=s.mk('B',True,tok);c,_=s.mk('C',True,tok)
  for win in (w,b,c):win.peer_controller.ensure()
  s.assertFalse(w.sync.isChecked())
  def pick(expected,accepted,chosen=()):
   result=[]
   def modal():
    dlg=s.app.activeModalWidget();saw=set()
    for i in range(dlg.list.count()):
     item=dlg.list.item(i);name=item.toolTip().split('/')[-1]
     if item.checkState()==Qt.Checked:saw.add(name)
     if item.flags()&Qt.ItemIsEnabled:item.setCheckState(Qt.Checked if name in chosen else Qt.Unchecked)
    result.append(saw);dlg.accept() if accepted else dlg.reject()
   C.QTimer.singleShot(50,modal);w.peer_controller.choose();s.assertEqual(result,[set(expected)])
  pick('ABC',False);s.assertFalse(w.sync.isChecked());s.assertFalse(b.sync.isChecked())
  pick('ABC',True,'B');s.wait(lambda:b.sync.isChecked() and not c.sync.isChecked())
  pick('AB',True,());s.wait(lambda:not b.sync.isChecked());pick('A',False)
  s.assertEqual(w.layout_data()['sync_peers'],[])
if __name__=='__main__':unittest.main()
