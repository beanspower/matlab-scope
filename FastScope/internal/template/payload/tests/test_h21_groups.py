"""Actual Qt tree events, committed layout, and cursor/hand event routing."""
import os,sys,unittest,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from PySide6.QtTest import QTest
import numpy as np
from fastscope.gui import ScopeWindow
Qt=C.Qt;SB=W.QMessageBox.StandardButton
class Groups(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.p=str(p.resolve())
    (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'v.bin','names':['a','b','c','d']}]}));(p/'done').touch();(p/'layout.enabled').touch()
    t=np.arange(101.)/100;np.column_stack([t,t,t+1,t+2,t+3]).astype('<f8').tofile(p/'v.bin')
    self.w=w=ScopeWindow([self.p]);w.resize(1100,700);w.show()
    end=time.monotonic()+8
    while time.monotonic()<end and (len(w.curves)!=4 or not w.view_ready):self.app.processEvents();QTest.qWait(15)
    self.assertEqual(len(w.curves),4);self.tree=w.tree
 def tearDown(self):
    self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True);self.w.stats_executor.shutdown(wait=True);self.tmp.cleanup()
 def item(self,ch):return self.tree.items[self.p,ch]
 def groups(self):return [self.item(ch).text(2) for ch in 'abcd']
 def set_groups(self,*v):
    w=self.w;w.tree_busy=True
    for i,n in enumerate(v):w.table.item(i,2).setText(n)
    w.tree_busy=False;w.mode.setCurrentIndex(2);w.rebuild()
 def test_rename_merge_single_cancel(self):
    self.set_groups('14','14','15','16')
    with patch.object(W.QMessageBox,'question',return_value=SB.Yes) as ask:self.item('a').setText(2,'AAA')
    self.assertEqual(self.groups(),['AAA','AAA','15','16']);self.assertEqual(ask.call_count,1)
    with patch.object(W.QMessageBox,'question',return_value=SB.Cancel):self.item('a').setText(2,'X')
    self.assertEqual(self.groups(),['AAA','AAA','15','16'])
    with patch.object(W.QMessageBox,'question',side_effect=[SB.Yes,SB.No]):self.item('b').setText(2,'15')
    self.assertEqual(self.groups(),['AAA','AAA','15','16'])
    with patch.object(W.QMessageBox,'question',return_value=SB.No):self.item('a').setText(2,'15')
    self.assertEqual(self.groups(),['15','AAA','15','16'])
    with patch.object(W.QMessageBox,'question',side_effect=[SB.Yes,SB.Yes]):self.item('a').setText(2,'16')
    self.assertEqual(self.groups(),['16','AAA','16','16']);self.assertEqual(len(self.w.plots),2)
    d=self.w.layout_data();self.assertEqual(d['records'][0]['a'][1],'16')
 def test_tree_drag_ctrl_selection(self):
    w=self.w;t=self.tree;vp=t.viewport();keys=list(w.keys);self.set_groups('A','B','C','D')
    def loc(ch):return C.QPoint(t.columnViewportPosition(0)+min(110,t.columnWidth(0)-2),t.visualItemRect(self.item(ch)).center().y())
    def drag(x,y):
        p0,p1=loc(x),loc(y);QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=p0);QTest.mouseMove(vp,p1);self.app.processEvents();self.assertIsNotNone(t._drop_at)
        QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=p1);self.app.processEvents()
    QTest.mouseClick(vp,Qt.MouseButton.LeftButton,pos=loc('a'));QTest.mouseClick(vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ControlModifier,pos=loc('b'))
    self.assertEqual(len(t.selectedItems()),2);drag('a','d')
    self.assertEqual(self.groups(),['D','D','C','D']);self.assertEqual(len(w.plots),2);self.assertEqual(keys,w.keys)
    d=w.layout_data();self.set_groups('1','2','3','4');w.apply_layout(d);self.assertEqual(self.groups(),['D','D','C','D'])
 def test_pressed_hand_and_cursor_priority(self):
    w=self.w;vb=w.plots[0].getViewBox();vp=w.graphics.viewport()
    pos=w.graphics.mapFromScene(vb.mapToScene(C.QPointF(vb.width()*.75,vb.height()*.5)));QTest.mouseMove(vp,pos)
    QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=pos);self.assertEqual(vp.cursor().shape(),Qt.CursorShape.ClosedHandCursor)
    QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=pos);self.assertEqual(vp.cursor().shape(),Qt.CursorShape.ArrowCursor)
    w.cursors.setChecked(True);at=w.lines[0][0].value();hit=w.graphics.mapFromScene(vb.mapViewToScene(C.QPointF(at,.5)))
    QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=hit);self.assertIsNotNone(w.cursor_drag);self.assertNotEqual(vp.cursor().shape(),Qt.CursorShape.ClosedHandCursor)
    QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=hit)
if __name__=='__main__':unittest.main()
