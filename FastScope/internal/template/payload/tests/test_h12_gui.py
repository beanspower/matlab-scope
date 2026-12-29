import json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtCore as C,QtWidgets as W,QtGui as G
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope import h12_ui as ux,h8_ui as ui
Qt=C.Qt
class H12(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)/'run';self.p.mkdir();(self.p/'done').touch()
    (self.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':[f'C{i}' for i in range(6)]}]}))
    self.t=np.linspace(0.,1.,2001);np.column_stack([self.t]+[np.sin(2*np.pi*(i+1)*10*self.t) for i in range(6)]).astype('<f8').tofile(self.p/'g.bin');self.open()
 def open(self):
    self.w=ScopeWindow([self.p]);self.w.resize(1024,600);self.w.show();self.wait(lambda:self.w.view_ready and len(self.w.plots)==6)
 def close(self):
    w=self.w;w.close();self.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True)
 def tearDown(self):self.close();self.tmp.cleanup()
 def wait(self,f):
    end=time.monotonic()+8
    while time.monotonic()<end:
        self.app.processEvents();QTest.qWait(10)
        if f():return
    self.fail(self.w.info.toPlainText()+' / '+self.w.statusBar().currentMessage())
 def wheel(self,pos,modifier,delta=-120):
    vp=self.w.graphics.viewport();ev=G.QWheelEvent(C.QPointF(pos),C.QPointF(vp.mapToGlobal(pos)),C.QPoint(),C.QPoint(0,delta),Qt.MouseButton.NoButton,modifier,Qt.ScrollPhase.ScrollUpdate,False);self.app.sendEvent(vp,ev);QTest.qWait(20)
 def test_wheel_and_wide_cursor_press(self):
    w=self.w;p=w.plots[0];v=p.getViewBox();view=w.graphics;vp=view.viewport();p.setYRange(-2,2,padding=0);self.app.processEvents();pos=view.mapFromScene(v.sceneBoundingRect().center());before=np.array(v.viewRange());sb=w.scroll.verticalScrollBar()
    self.wheel(pos,Qt.KeyboardModifier.NoModifier);self.assertGreater(sb.value(),0);np.testing.assert_allclose(v.viewRange(),before)
    sb.setValue(0);p.setYRange(-2,2,padding=0);w.arm_zoom(0);before=np.array(v.viewRange());self.wheel(pos,Qt.KeyboardModifier.ControlModifier,120)
    self.assertLess(np.ptp(v.viewRange()[0]),np.ptp(before[0]));np.testing.assert_allclose(v.viewRange()[1],before[1])
    w.arm_zoom(1);before=np.array(v.viewRange());self.wheel(pos,Qt.KeyboardModifier.AltModifier,120);self.assertLess(np.ptp(v.viewRange()[1]),np.ptp(before[1]));np.testing.assert_allclose(v.viewRange()[0],before[0])
    w.cursors.setChecked(True);line=w.lines[0][0];at=line.value();old=np.array(v.viewRange());hit=view.mapFromScene(v.mapViewToScene(C.QPointF(at,0)))+C.QPoint(7,0)
    QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=hit);self.assertIsNotNone(w.cursor_drag)
    QTest.mouseMove(vp,hit+C.QPoint(40,0));QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=hit+C.QPoint(40,0))
    self.assertGreater(line.value(),at);np.testing.assert_allclose(v.viewRange(),old)
 def test_axis_dialog_precision_layout_and_style(self):
    w=self.w;p=w.plots[0];vp=w.graphics.viewport()
    def edit_x():
        d=self.app.activeModalWidget();d.findChild(W.QComboBox).setCurrentText('ms');a,b=d.findChildren(W.QLineEdit);a.setText('200');b.setText('600')
        d.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Ok).click()
    def dbl(side,fn):
        pos=w.graphics.mapFromScene(p.getAxis(side).mapRectToScene(p.getAxis(side).rect()).center());C.QTimer.singleShot(35,fn);QTest.mouseDClick(vp,Qt.MouseButton.LeftButton,pos=pos);self.app.processEvents()
    dbl('bottom',edit_x);self.assertEqual(w.x_unit,'ms')
    for pp in w.plots:np.testing.assert_allclose(pp.viewRange()[0],[.2,.6]);self.assertEqual(pp.getAxis('bottom').scale,1000.)
    def edit_y():
        d=self.app.activeModalWidget();d.findChild(W.QCheckBox).setChecked(False);d.findChild(W.QSpinBox).setValue(5)
        a,b=[obj for obj in d.findChildren(W.QLineEdit) if obj.parent() is d];a.setText('-3');b.setText('4');d.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Ok).click()
    dbl('left',edit_y);np.testing.assert_allclose(p.viewRange()[1],[-3,4]);self.assertEqual(p.getAxis('left').tickStrings([.123456],1,.001),['0.12346'])
    k=w.keys[0];w.tree.setCurrentItem(w.tree.items[k])
    def set_opacity():
        d=self.app.activeModalWidget();ctl=next(o for o in d.findChildren(W.QSpinBox) if o.suffix().strip()=='%');ctl.setValue(38)
        d.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Ok).click()
    C.QTimer.singleShot(35,set_opacity);ui.edit_style(w);self.assertAlmostEqual(w.curves[k].opacity(),.38)
    d=w.layout_data();w.x_unit='s';w.axis_y={};w.apply_layout(d);self.assertEqual(w.x_unit,'ms');self.assertEqual(w.plots[0].getAxis('left').precision,5);self.assertFalse(p is w.plots[0])
    self.assertFalse(w.plots[0].menuEnabled());self.assertTrue(w.plots[0].getViewBox().menuEnabled());self.assertFalse(w.windowIcon().isNull())
 def test_fft_config_and_complete_archive(self):
    w=self.w;w.tree.setCurrentItem(w.tree.items[str(self.p),'C1'])
    def choose():
        d=self.app.activeModalWidget();src=d.findChild(W.QComboBox,'fft_source');self.assertIn('C1',src.currentText())
        a,b,c=d.findChildren(W.QComboBox);b.setCurrentIndex(2);lo,hi=d.findChildren(W.QLineEdit);lo.setText('.1');hi.setText('.8');c.setCurrentIndex(3);d.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Ok).click()
    C.QTimer.singleShot(40,choose);w.request_analysis('fft');self.wait(lambda:len(w.result_windows)==1)
    self.assertIn('C1',w.result_windows[0].windowTitle());self.assertIn('blackman',w.info.toPlainText())
    f,amp=w.result_windows[0].getPlotItem().listDataItems()[0].getData();self.assertAlmostEqual(f[np.argmax(amp)],20,delta=1.5)
    dest=self.p.with_name('saved')
    with patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(dest),'*')):ux.archive_dialog(w)
    self.wait(lambda:(dest/'manifest.json').is_file());self.assertEqual((dest/'g.bin').read_bytes(),(self.p/'g.bin').read_bytes())
    (self.p/'done').unlink();ux.archive_dialog(w);self.assertIn('尚未正常结束',w.info.toPlainText())
 def test_same_run_unmarked_reopen_and_compare_isolation(self):
    (self.p/'done').unlink();w=self.w;w.follow.setChecked(False);w.plots[0].setXRange(.22,.48,padding=0)
    self.close();self.assertTrue((self.p/ux.STATE).exists());self.open();w=self.w
    self.assertFalse(w.follow.isChecked());np.testing.assert_allclose(w._xlim(),[.22,.48])
    with (self.p/'g.bin').open('ab') as fh:np.array([1.123]+[10.]*6,'<f8').tofile(fh)
    QTest.qWait(500);self.assertEqual(w.bounds[str(self.p)][1],1.);np.testing.assert_allclose(w._xlim(),[.22,.48])
    w.follow.setChecked(True);self.wait(lambda:abs(w._xlim()[1]-1.123)<1e-8);self.close();self.open();w=self.w
    self.assertTrue(w.follow.isChecked());np.testing.assert_allclose(w._xlim(),[.863,1.123]);old=json.loads((self.p/ux.STATE).read_text())['x']
    from shutil import copytree
    q=self.p.with_name('comparison');copytree(self.p,q);w.open_run(q);self.wait(lambda:len(w.paths)==2);w.manual();w.plots[0].setXRange(0,.2,padding=0);w.save_view()
    self.assertEqual(json.loads((self.p/ux.STATE).read_text())['x'],old)
