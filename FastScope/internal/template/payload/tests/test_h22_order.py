"""H23: real Y-axis text hover/click/drag with no new title row, sample or zoom reset."""
import os,sys,unittest,tempfile,json,time
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
from PySide6 import QtCore as C,QtWidgets as W,QtGui as G
from PySide6.QtTest import QTest
import numpy as np
from fastscope.gui import ScopeWindow
from fastscope import h22_order
Qt=C.Qt

class Order(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def start(self):
    w=ScopeWindow([self.p]);w.resize(1120,880);w.show();end=time.monotonic()+8
    while time.monotonic()<end and (len(w.curves)!=4 or not w.view_ready):self.app.processEvents();QTest.qWait(10)
    self.assertEqual(len(w.curves),4);return w
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name);self.p=str(p.resolve())
    (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'v.bin','names':['a','b','c','d']}]}));(p/'done').touch();(p/'layout.enabled').touch()
    t=np.arange(101.)/100;np.column_stack([t,t,t+1,t+2,t+3]).astype('<f8').tofile(p/'v.bin')
    self.w=w=self.start();w.tree_busy=True
    for i,g in enumerate(('AAA','B','C','D')):w.table.item(i,2).setText(g)
    w.tree_busy=False;w.mode.setCurrentIndex(2);w.rebuild();self.app.processEvents()
 def close(self):
    self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True);self.w.stats_executor.shutdown(wait=True)
 def tearDown(self):self.close();self.tmp.cleanup()
 def seq(self):return [p.group_header.name for p in sorted(self.w.group_plots.values(),key=lambda p:p.scenePos().y())]
 def pos(self,n,action='drag'):
    h=self.w.group_plots[n].group_header;r=h.rect()
    y=r.center().y() if action=='drag' else h.arrow_height*.5 if action=='up' else r.bottom()-h.arrow_height*.5
    return self.w.graphics.mapFromScene(h.mapToScene(C.QPointF(r.center().x(),y)))
 def test_hover_step_drag_persist(self):
    w=self.w;vp=w.graphics.viewport();names=self.seq();self.assertEqual(names,['AAA','B','C','D'])
    b=w.group_plots['B'];w.plots[0].setXRange(.12,.54,padding=0);b.setYRange(9.,12.,padding=0)
    curves=dict(w.curves);keys=list(w.keys);curs=list(w.cursor)
    h=b.group_header
    # Offscreen QPA shares the OS pointer across previous test windows. Deliver
    # two physical-coordinate Qt mouse moves to this view's viewport (not the
    # header or scene) so normal hit testing and hover enter/leave are exercised.
    w.activateWindow();vp.setFocus();self.app.processEvents()
    def move_to(pt):
        ev=G.QMouseEvent(C.QEvent.Type.MouseMove,C.QPointF(pt),C.QPointF(vp.mapToGlobal(pt)),Qt.NoButton,Qt.NoButton,Qt.NoModifier)
        self.app.sendEvent(vp,ev);QTest.qWait(40)
    move_to(self.pos('B')+C.QPoint(32,0));move_to(self.pos('B'));self.assertTrue(h.hover)
    self.assertFalse(w.group_plots['AAA'].group_header.enabled('up'));self.assertFalse(w.group_plots['D'].group_header.enabled('down'))
    QTest.mouseClick(vp,Qt.MouseButton.LeftButton,pos=self.pos('B','up'));self.app.processEvents()
    self.assertEqual(self.seq(),['B','AAA','C','D']);self.assertEqual(w.curves,curves);self.assertEqual(w.keys,keys)
    self.assertEqual(tuple(b.viewRange()[1]),(9.,12.));np.testing.assert_allclose(w._xlim(),(.12,.54));self.assertEqual(w.cursor,curs)
    p0=self.pos('D');p1=self.pos('AAA');QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=p0);QTest.mouseMove(vp,p1);QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=p1);self.app.processEvents()
    self.assertEqual(self.seq(),['B','D','AAA','C'])
    self.close();self.w=self.start();self.assertEqual(self.seq(),['B','D','AAA','C'])
 def test_only_axis_label_owns_gesture(self):
    from unittest import mock
    w=self.w;vp=w.graphics.viewport()
    for sz in ((850,640),(1240,920)):
        w.resize(*sz);QTest.qWait(30);self.app.processEvents()
        p=w.group_plots['B'];axis=p.getAxis('left');h=p.group_header
        self.assertIs(h.parentItem(),axis)
        self.assertIs(p.layout.itemAt(0,1),p.titleLabel)
        self.assertLessEqual(p.titleLabel.height(),2)
        self.assertTrue(h.geometry().intersects(axis.label.mapRectToParent(axis.label.boundingRect())))
        self.assertLess(h.geometry().right(),axis.rect().right()-8)
        self.assertEqual(h.action(h.mapFromScene(axis.label.mapToScene(axis.label.boundingRect().center()))),'drag')
        self.assertEqual(h.action(h.mapFromScene(w.graphics.mapToScene(self.pos('B','up')))),'up')
        self.assertEqual(h.action(h.mapFromScene(w.graphics.mapToScene(self.pos('B','down')))),'down')
        tick=w.graphics.mapFromScene(axis.mapToScene(C.QPointF(axis.rect().right()-6,axis.rect().center().y())))
        with mock.patch('fastscope.h12_ui.axis_dialog') as dialog:
            QTest.mouseDClick(vp,Qt.MouseButton.LeftButton,pos=tick);QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=tick)
            self.assertEqual(dialog.call_count,1);self.assertEqual(dialog.call_args.args,(w,p,False))
        self.assertEqual(self.seq(),['AAA','B','C','D'])
 def test_hidden_rename_merge_mode(self):
    w=self.w;h22_order.move(w,'D','B');self.assertEqual(self.seq(),['AAA','D','B','C'])
    w.table.item(1,0).setCheckState(Qt.CheckState.Unchecked);self.assertEqual(self.seq(),['AAA','D','C'])
    w.tree.items[(self.p,'d')].setText(2,'NEW');self.assertEqual(self.seq(),['AAA','NEW','C'])
    w.table.item(1,0).setCheckState(Qt.CheckState.Checked);self.assertEqual(self.seq(),['AAA','NEW','B','C'])
    for mode in (0,1,3):w.mode.setCurrentIndex(mode);self.assertEqual(w.group_plots,{})
    w.mode.setCurrentIndex(2);self.assertEqual(self.seq(),['AAA','NEW','B','C'])
    w.tree._drag_merge(((self.p,'b'),),(self.p,'c'));self.assertEqual(self.seq(),['AAA','NEW','C'])
    self.assertEqual(w.layout_data()['group_order'],['AAA','NEW','C'])
if __name__=='__main__':unittest.main()
