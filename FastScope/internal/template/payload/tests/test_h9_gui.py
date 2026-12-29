"""Qt tests for persistent tools, explicit range/cursor policy and channel grouping."""
import json,os,sys,tempfile,time,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W,QtCore as C,QtGui as G
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope import h8_ui
Qt=C.Qt
class H9(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.names=['A','B','C','D']
    (self.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':self.names}]}));(self.p/'done').touch();(self.p/'layout.enabled').touch()
    t=np.linspace(0.,1.,2049);np.c_[t,t,1e8+t*1e-6,1e-13*t,t*t].astype('<f8').tofile(self.p/'g.bin')
    self.w=ScopeWindow([self.p]);self.w.show();self.wait(lambda:len(self.w.curves)==4 and not self.w.fit_pending and self.w.curves[str(self.p),'A'].xData is not None)
 def wait(self,fn):
    end=time.monotonic()+6
    while time.monotonic()<end:
        self.app.processEvents();QTest.qWait(10)
        if fn():return
    self.fail(self.w.info.toPlainText()+' '+self.w.statusBar().currentMessage())
 def tearDown(self):
    self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True);self.tmp.cleanup()
 def test_zoom_actions_cursors_and_labels(self):
    w=self.w;bar=w.findChild(W.QToolBar);vp=w.graphics.viewport();act=w.zoom_actions
    self.assertTrue(act[2].isChecked());bar.widgetForAction(act[0]).click();self.assertEqual([a.isChecked() for a in act.values()],[True,False,False])
    self.assertLess(bar.widgetForAction(act[2]).geometry().right(),w.follow.geometry().left())
    for mode,key in [(1,Qt.Key.Key_2),(2,Qt.Key.Key_3)]:
        QTest.keyClick(vp,key);self.assertTrue(act[mode].isChecked());self.assertTrue(all(p.getViewBox().zoom_mode==mode for p in w.plots))
    w.arm_zoom(0);self.assertTrue(bar.widgetForAction(act[0]).isChecked())
    w.cursors.setChecked(True);w.y_cursors.setChecked(True);self.wait(lambda:not w.y_pending);v=w.plots[0].getViewBox();vv=v.scene().views()[0]
    w.lines[0][0].setValue(.48);w.lines[0][1].setValue(.98)
    yc=list(w.y_pairs.values());orig_y=[tuple(h.value() for h in pair) for _,pair in yc]
    for _ in range(2):
        def pos(x,y):return vv.mapFromScene(v.mapToScene(C.QPointF(v.width()*x,v.height()*y)))
        a,b=pos(.2,.45),pos(.8,.65);QTest.mouseMove(vp,a);QTest.mousePress(vp,Qt.MouseButton.RightButton,pos=a);QTest.mouseMove(vp,a+(b-a)*.5);QTest.qWait(15);QTest.mouseMove(vp,b);QTest.qWait(15)
        self.assertTrue(v.band.isVisible());self.assertEqual(v.axis_lock,0);QTest.mouseRelease(vp,Qt.MouseButton.RightButton,pos=b);self.app.processEvents()
        self.assertTrue(act[0].isChecked());self.assertEqual(w.cursor[0],.48);self.assertLess(w.cursor[1],w._xlim()[1]);self.assertGreater(abs(np.diff(w.cursor)[0]),.01)
    self.assertEqual(orig_y,[tuple(h.value() for h in pair) for _,pair in yc]);xa=tuple(w.cursor);xb=w._xlim()
    p,y=yc[0];y[0].setValue(.4);y[1].setValue(8);w.auto_y();self.wait(lambda:y[1].value()<1)
    self.assertEqual(y[0].value(),.4);self.assertEqual(xa,tuple(w.cursor));self.assertEqual(xb,w._xlim())
    QTest.qWait(30);w.align_axes();self.app.processEvents()
    for width in (1080,850):
        w.resize(width,750);QTest.qWait(80);self.app.processEvents();r=[p.getViewBox().sceneBoundingRect() for p in w.plots]
        self.assertLess(max(a.left() for a in r)-min(a.left() for a in r),1.1);self.assertLess(max(a.right() for a in r)-min(a.right() for a in r),1.1)
    ax=p.getAxis('left');labels=ax.tickStrings([.00000001,.00000002],1.,1e-8);self.assertTrue(all(len(t)<9 for t in labels))
    self.assertEqual(len(set(ax.tickStrings([1e8,1e8+1e-6],1.,1e-6))),2)
 def test_multiselect_eye_context_and_model(self):
    w=self.w;tree=w.tree;vp=tree.viewport();path=str(self.p);it=[tree.items[path,k] for k in self.names]
    def click(i,col=0,modifier=Qt.KeyboardModifier.NoModifier):
        r=tree.visualItemRect(it[i]);pos=C.QPoint(tree.columnViewportPosition(col)+(28 if col==0 else 8),r.center().y());QTest.mouseClick(vp,Qt.MouseButton.LeftButton,modifier,pos);self.app.processEvents()
    click(0);click(2,modifier=Qt.KeyboardModifier.ControlModifier);self.assertEqual(len(tree.selectedItems()),2)
    click(3,1);self.assertEqual(len(tree.selectedItems()),2);self.assertNotIn((path,'D'),w.curves)
    chosen=[]
    def menu_action():
        m=W.QApplication.activePopupWidget();act=next(a for a in m.actions() if '合并选中' in a.text());chosen.append(act.isEnabled());act.trigger();m.close()
    C.QTimer.singleShot(50,menu_action);tree.context(tree.visualItemRect(it[2]).center());self.assertEqual(chosen,[True])
    self.assertEqual(w.mode.currentIndex(),2);g=lambda i:w.table.item(i,2).text()
    self.assertEqual(g(0),g(2));self.assertNotEqual(g(0),g(1));self.assertNotEqual(g(1),g(3));self.assertEqual(len(w.plots),2)
    w.schedule_layout();w.flush_layout();doc=json.loads((self.p/'layout.current.json').read_text());saved=[g(i) for i in range(4)]
    click(0);click(2,modifier=Qt.KeyboardModifier.ShiftModifier);self.assertEqual(len(tree.selectedItems()),3)
    tree.group_selected(False);self.assertEqual(len(set(g(i) for i in range(4))),4);self.assertEqual(g(3),saved[3])
    w.apply_layout(doc);self.assertEqual([g(i) for i in range(4)],saved);self.assertNotIn((path,'D'),w.curves)
 def test_follow_freeze_and_icons(self):
    w=self.w;self.assertEqual(w.follow.text(),'实时跟随');w.plots[0].setXRange(.2,.45,padding=0);w.follow.setChecked(True);self.wait(lambda:abs(w._xlim()[0]-.75)<1e-9)
    w.follow.setChecked(False);old=w._xlim()
    with (self.p/'g.bin').open('ab') as f:np.array([1.5,1,2,3,4],'<f8').tofile(f)
    QTest.qWait(420);self.assertEqual(w.bounds.get(str(self.p)),(0,1));self.assertEqual(old,w._xlim())
    w.follow.setChecked(True);self.wait(lambda:w._xlim()==(1.25,1.5))
    def alpha(tag):
        img=h8_ui.icon(tag).pixmap(26,26).toImage();return np.array([[img.pixelColor(x,y).alpha() for x in range(26)] for y in range(26)])
    for x,y in [('full','ay'),('x','y')]:
        a,b=alpha(x),alpha(y);self.assertLess(np.mean(abs(np.rot90(a,-1)-b)),4)
    bar=w.findChild(W.QToolBar);cursor=next(a for a in bar.actions() if '时间游标' in a.text());QTest.keyClick(w.graphics.viewport(),Qt.Key.Key_X);self.assertTrue(cursor.isChecked())
