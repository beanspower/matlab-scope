"""H21 measurement: actual selectors, independent identities, progress/cancel, sole X note."""
import os,sys,json,time,threading,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
import numpy as np
from fastscope import gui,h21_measure as mx
from fastscope.data import Run
from fastscope.gui import ScopeWindow
Qt=C.Qt
class Measure(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):s.tmp=tempfile.TemporaryDirectory();s.ws=[]
 def tearDown(s):
  for w in s.ws:s.close(w)
  s.tmp.cleanup()
 def close(s,w):
  w.close();s.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True)
 def mk(s,n,names=('GH','GL','VD'),length=300):
  p=Path(s.tmp.name)/str(n);p.mkdir()
  (p/'manifest.json').write_text(json.dumps(dict(version=1,run_id=str(n),groups=[dict(file='g',names=list(names),displayNames=list(names),connected=True)])))
  x=np.linspace(0,1,length);np.column_stack([x]+[x*i for i in range(1,len(names)+1)]).astype('<f8').tofile(p/'g')
  (p/'layout.enabled').touch();(p/'done').touch();return str(p)
 def w(s,p):
  w=ScopeWindow([p],owned=True);w.resize(980,720);w.show();s.ws.append(w);s.wait(lambda:w.view_ready);return w
 def wait(s,fn):
  end=time.monotonic()+8
  while time.monotonic()<end:
   s.app.processEvents();QTest.qWait(12)
   if fn():return
  s.fail('timed out')
 def pick(s,button,which):
  checked=[]
  def act():
   d=s.app.activeModalWidget();tree=d.findChild(W.QListWidget)
   for i in range(tree.count()):
    it=tree.item(i);it.setCheckState(Qt.CheckState.Checked if i in which else Qt.CheckState.Unchecked)
   checked.extend(which);d.accept()
  C.QTimer.singleShot(20,act);button.click();s.assertCountEqual(checked,which)
 def test_two_selectors_reopen_rerun_and_changed_wire(s):
  p=s.mk('first');w=s.w(p);w.cursors.setChecked(True);w.measure();s.wait(lambda:w.stats_table.rowCount()==3 and w.points.rowCount()==3)
  # Distinct, arbitrary choices, including a subsequently hidden readout channel.
  hdr=w.points.horizontalHeader();hdr.pick.click()
  menu=hdr.popup;items=menu.findChild(W.QListWidget)
  for j in range(items.count()):items.item(j).setCheckState(Qt.CheckState.Checked if j==2 else Qt.CheckState.Unchecked)
  next(b for b in menu.findChildren(W.QPushButton) if b.text()=='确定').click()
  s.pick(w.stats_select_btn,[0,1])
  w.table.item(2,0).setCheckState(Qt.CheckState.Unchecked)
  s.wait(lambda:w.points.rowCount()==1 and w.stats_table.rowCount()==2 and not w.stats_bar.isVisible())
  s.assertIn('VD',w.points.item(0,0).text());s.assertIn('GL',w.stats_table.item(1,0).text())
  s.close(w);s.ws.remove(w);w=s.w(p);s.assertEqual(mx.selected(w,'x'),((p,'VD'),));s.assertEqual(mx.selected(w,'stats'),((p,'GH'),(p,'GL')))
  z=s.mk('next',('GH','GL','NEW'));w.request_switch(z,'-');s.wait(lambda:z in w.paths and w.view_ready)
  s.assertEqual(mx.selected(w,'x'),());s.assertEqual(mx.selected(w,'stats'),((z,'GH'),(z,'GL')))
  w.measure();s.pick(w.stats_select_btn,[]);s.wait(lambda:w.stats_table.rowCount()==0 and '尚未选择' in w.stats_hint.text())
  s.assertEqual(w.layout_data()['measure_selection']['stats'],[])
 def test_progress_selective_work_and_cancel(s):
  p=s.mk('many',length=160000);w=s.w(p);w.cursors.setChecked(True);w.measure();s.wait(lambda:w.stats_table.rowCount()==3);s.pick(w.stats_select_btn,[1])
  s.wait(lambda:w.stats_future is None and w.stats_table.rowCount()==1)
  calls=[];meters=[];fn=gui.interval_job;raw=Run.iter_raw;started=[];beat=[]
  def logged(*args):
   started.append(args[5]);meters.append(args[-1]);return fn(*args)
  def pause(r,ch,a,b,**kw):
   calls.append(ch)
   for rows in raw(r,ch,a,b,chunk_samples=3200,**kw):time.sleep(.004);yield rows
  tim=C.QTimer();tim.setInterval(10);tim.timeout.connect(lambda:beat.append(True));tim.start()
  with patch.object(gui,'interval_job',side_effect=logged),patch.object(Run,'iter_raw',pause):
   w.lines[0][0].setValue(.03);s.wait(lambda:w.stats_bar.isVisible() and 0<w.stats_bar.value()<98)
   first=started[-1];w.lines[0][0].setValue(.17);w.lines[0][0].setValue(.26);w.lines[0][0].sigPositionChangeFinished.emit(w.lines[0][0])
   s.wait(lambda:w.stats_future is None and not w.stats_bar.isVisible() and 'A = 0.26' in w.stats_header.text())
   s.assertTrue(first.is_set());s.assertGreaterEqual(len(started),2);s.assertEqual(set(calls),{'GL'});s.assertGreater(len(beat),5)
   i=[w.stats_table.horizontalHeaderItem(n).text() for n in range(w.stats_table.columnCount())].index('最小值')
   s.assertAlmostEqual(float(w.stats_table.item(0,i).text()),.52,delta=.0001)
  tim.stop()
 def test_cursor_note_moves_once_and_clamps(s):
  w=s.w(s.mk('lines'));w.cursors.setChecked(True);s.wait(lambda:w.x_note is not None and w.x_note.isVisible())
  for idx in (0,1):
   v=w.plots[idx].getViewBox();view=v.scene().views()[0];vp=view.viewport()
   y=sum(v.viewRange()[1])/2
   def pos(x):return view.mapFromScene(v.mapViewToScene(C.QPointF(x,y)))
   start=pos(w.cursor[0]);end=pos(v.viewRange()[0][1]-.0002)
   QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=start);QTest.mouseMove(vp,end);QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=end);s.app.processEvents()
   s.assertIs(w.x_note_vb,v);s.assertTrue(w.x_note.isVisible());s.assertIn('Δt =',w.x_note.label.text());s.assertIn('f =',w.x_note.label.text())
   actual=w.x_note.mapRectToParent(w.x_note.rect());s.assertLessEqual(actual.right(),v.width()+1)
   linked=[i for p in w.plots for i in p.getViewBox().childItems() if hasattr(i,'label') and isinstance(i,W.QGraphicsRectItem)]
   s.assertEqual(linked,[w.x_note]);hold=w.x_note.pos();QTest.mouseMove(vp,pos(w.cursor[1]));s.assertEqual(hold,w.x_note.pos())
  w.lines[1][0].setValue(w.cursor[1]);s.wait(lambda:'f = —' in w.x_note.label.text())
  w.cursors.setChecked(False);s.assertIsNone(w.x_note)
