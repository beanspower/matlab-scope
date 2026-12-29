"""H11 real Qt: arrow key focus, frame-preserving pan, current-window follow,
cursor splitter and first-frame index progress from the real loader."""
import os,sys,time,tempfile,unittest,json,threading
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W,QtCore as C,QtGui as G
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope.data import Run
Qt=C.Qt
class H11(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.w=ScopeWindow();self.w.resize(1024,680);self.w.show();self.w.activateWindow()
 def close(self):
    if self.w:self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True);self.w.stats_executor.shutdown(wait=True);self.w=None
 def tearDown(self):self.close();self.tmp.cleanup()
 def data(self,count=4001):
    (self.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'names':['T','sq'],'file':'g.bin'}]}))
    t=np.linspace(0,1,count);np.c_[t,t,t*t].astype('<f8').tofile(self.p/'g.bin');(self.p/'done').touch();(self.p/'layout.enabled').touch()
 def wait(self,f,msg=''):
    until=time.monotonic()+8
    while time.monotonic()<until:
        self.app.processEvents();QTest.qWait(9)
        if f():return
    self.fail(msg or self.w.info.toPlainText()+' '+self.w.stage)
 def prep(self):self.data();self.w.open_run(self.p);self.wait(lambda:len(self.w.plots)==2 and not self.w.fit_pending and self.w.bounds.get(str(self.p))==(0,1))
 def test_arrows_focus_repeat_clamp_follow(self):
    self.prep();w=self.w;ps=w.plots;vp=w.graphics.viewport();w.graphics.setFocus()
    ps[0].setXRange(.25,.65,padding=0);ps[0].setYRange(-9,5,padding=0);ps[1].setYRange(-3,4,padding=0);saved=[tuple(p.viewRange()[1]) for p in ps]
    QTest.keyClick(vp,Qt.Key.Key_Left);np.testing.assert_allclose(w._xlim(),(.21,.61))
    e=G.QKeyEvent(C.QEvent.Type.KeyPress,Qt.Key.Key_Right,Qt.KeyboardModifier.NoModifier,'',True,1)
    W.QApplication.sendEvent(vp,e);np.testing.assert_allclose(w._xlim(),(.25,.65))
    w.follow.setChecked(True);self.wait(lambda:abs(w._xlim()[1]-1)<1e-12);self.assertAlmostEqual(w.span.value(),.40,places=13)
    QTest.keyClick(vp,Qt.Key.Key_Left);self.assertFalse(w.follow.isChecked());np.testing.assert_allclose(w._xlim(),(.56,.96))
    for _ in range(25):QTest.keyClick(vp,Qt.Key.Key_Left)
    np.testing.assert_allclose(w._xlim(),(0,.4));np.testing.assert_allclose(ps[1].viewRange()[0],(0,.4))
    self.assertEqual([tuple(p.viewRange()[1]) for p in ps],saved)
    for target in (w.tree,w.mode):
        target.setFocus();QTest.keyClick(target,Qt.Key.Key_Right);np.testing.assert_allclose(w._xlim(),(0,.4))
    w.tree.setCurrentItem(w.tree.items[str(self.p),'T']);w.tree.editItem(w.tree.currentItem(),0);self.wait(lambda:isinstance(self.app.focusWidget(),W.QLineEdit))
    QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_Right);np.testing.assert_allclose(w._xlim(),(0,.4))
 def test_sidebar_default_released_space_and_restored_fraction(self):
    self.prep();w=self.w;self.assertTrue(w.readout.isHidden());self.assertTrue(w.info.isHidden());self.assertTrue(w.span.isHidden())
    self.assertTrue(w.span not in [w.findChild(W.QToolBar).widgetForAction(a) for a in w.findChild(W.QToolBar).actions()])
    height=w.tree.height();w.cursors.setChecked(True);self.app.processEvents();self.assertFalse(w.readout.isHidden());self.assertLess(w.tree.height(),height)
    w.side_split.setSizes([360,215]);w.panel_moved();saved=w.panel_ratio;self.assertTrue(.2<saved<.5)
    w.cursors.setChecked(False);self.app.processEvents();self.assertTrue(w.readout.isHidden());self.assertGreater(w.tree.height(),height*.95)
    w.cursors.setChecked(True);self.app.processEvents();a,b=w.side_split.sizes();self.assertAlmostEqual(b/(a+b),saved,delta=.02)
    d=w.layout_data();self.assertEqual(d['cursor_fraction'],saved);w.apply_layout(dict(d,xcursor=False,cursor_fraction=.5));self.assertTrue(w.readout.isHidden());self.assertEqual(w.panel_ratio,.5)
 def test_data_progress_overlay_bytes_and_no_periodic_popup(self):
    self.data(500000);w=self.w;original=Run.prepare_index;release=threading.Event();seen=[]
    def gated(run,*args,progress=None,**kw):
        def cb(done,total):
            seen.append((done,total));progress(done,total)
            if done and done<total:release.wait(3)
        return original(run,*args,progress=cb if progress else None,**kw)
    try:
        with patch.object(Run,'prepare_index',gated):
            w.open_run(self.p);self.wait(lambda:w.overlay.isVisible() and w.overlay_bar.maximum()==100 and 0<w.overlay_bar.value()<100)
            self.assertIn('MiB',w.overlay_detail.text());self.assertIn('整条记录',w.overlay_detail.text())
            self.assertLess((w.overlay.geometry().center()-w.scroll.viewport().rect().center()).manhattanLength(),5)
            done,total=seen[-1];self.assertEqual(w.overlay_bar.value(),done*100//total)
            release.set();self.wait(lambda:not w.load_pending and not w.overlay.isVisible());self.assertTrue(w.stage.startswith('已完成'))
            QTest.qWait(350);self.assertFalse(w.overlay.isVisible());self.assertTrue(any(d==t for d,t in seen))
    finally:release.set()
