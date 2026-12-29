import os,sys,time,tempfile,json,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W,QtCore as C
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow
from fastscope import h8_ui as ui
Qt=C.Qt
class H8(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
 def wait(self,p):
    end=time.monotonic()+8
    while time.monotonic()<end:
        self.app.processEvents()
        if p():return
        time.sleep(.008)
    self.fail(self.w.info.toPlainText()+' | '+self.w.statusBar().currentMessage())
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name);self.p=str(self.path.resolve())
    t=np.arange(4001)*.00025;gate=(np.floor((t+1e-6)*20)%2).astype(float);v=np.where(t<.1,1000.,np.sin(t*50))
    doc={'version':1,'groups':[{'file':'analog.bin','names':['V','const','empty'],'interpolation':'linear'},{'file':'gate.bin','names':['Gate'],'dtype':'boolean'}]}
    (self.path/'manifest.json').write_text(json.dumps(doc));(self.path/'done').touch();(self.path/'layout.enabled').touch()
    np.c_[t,v,t*0+2,t*np.nan].astype('<f8').tofile(self.path/'analog.bin');np.c_[t,gate].astype('<f8').tofile(self.path/'gate.bin')
    self.w=w=ScopeWindow([self.p]);w.show();self.wait(lambda:len(w.curves)==4 and w.curves[self.p,'V'].xData is not None)
 def tearDown(self):
    self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True);self.tmp.cleanup()
 def test_zoom_y_menu_icons_and_tree(self):
    w=self.w;self.assertEqual([a.text() for a in w.menuBar().actions()],['文件','编辑','视图','曲线','坐标轴','游标','测量','帮助'])
    bar=w.findChild(W.QToolBar);self.assertGreaterEqual(sum(not a.icon().isNull() for a in bar.actions()),8)
    for p in w.plots:
        p.mouseHovering=True;p.updateButtons();self.assertFalse(p.autoBtn.isVisible())
    w.plots[0].setXRange(.3,.65,padding=0);self.wait(lambda:abs(w._xlim()[0]-.3)<1e-12)
    for p in w.plots:p.setYRange(-90,90,padding=0)
    before=[tuple(p.viewRange()[0]) for p in w.plots];QTest.keyClick(w.graphics.viewport(),Qt.Key.Key_V)
    self.wait(lambda:w.plots[0].viewRange()[1][1]<2)
    self.assertEqual(before,[tuple(p.viewRange()[0]) for p in w.plots]);self.assertLess(w.plots[1].viewRange()[1][0],2);self.assertGreater(w.plots[1].viewRange()[1][1],2)
    np.testing.assert_allclose(w.plots[2].viewRange()[1],[-90,90])
    self.assertTrue(np.any(np.diff(w.curves[self.p,'Gate'].xData)==0))
    parent=w.tree.nodes[self.p];child=parent.child(0)
    def click_eye(it):
        r=w.tree.visualItemRect(it);pt=C.QPoint(w.tree.columnViewportPosition(1)+8,r.center().y());QTest.mouseClick(w.tree.viewport(),Qt.MouseButton.LeftButton,pos=pt);self.app.processEvents()
    click_eye(child);self.assertEqual(len(w.visible()),3);click_eye(parent);self.assertEqual(len(w.visible()),4);click_eye(parent);self.assertEqual(len(w.visible()),0);click_eye(parent)
    self.assertEqual(len(w.visible()),4);w.fit_all();self.wait(lambda:not w.fit_pending)
 def test_toolbar_zoom_tools(self):
    w=self.w;bar=w.findChild(W.QToolBar);v=w.plots[0].getViewBox();view=v.scene().views()[0];vp=view.viewport()
    for label,axis in [('横向框选',0),('纵向框选',1),('矩形框选',None)]:
        act=next(a for a in bar.actions() if a.text().startswith(label));bar.widgetForAction(act).click()
        p0=view.mapFromScene(v.mapToScene(C.QPointF(v.width()*.18,v.height()*.18)));p1=view.mapFromScene(v.mapToScene(C.QPointF(v.width()*.72,v.height()*.78)))
        QTest.mouseMove(vp,p0);QTest.qWait(10);QTest.mousePress(vp,Qt.MouseButton.RightButton,pos=p0);QTest.mouseMove(vp,p0+(p1-p0)*.5);QTest.qWait(15);QTest.mouseMove(vp,p1);self.app.processEvents()
        self.assertTrue(v.band.isVisible());self.assertEqual(v.axis_lock,axis);self.assertTrue(all(getattr(pl.getViewBox(),'armed',None) is None for pl in w.plots))
        QTest.mouseRelease(vp,Qt.MouseButton.RightButton,pos=p1);self.app.processEvents()
    yr=tuple(v.viewRange()[1]);w.full_time();self.wait(lambda:not w.fit_pending);self.assertEqual(yr,tuple(v.viewRange()[1]));np.testing.assert_allclose(w._xlim(),(0,1))
 def test_style_dialog_stats_and_layout(self):
    w=self.w;w.tree.setCurrentItem(w.tree.items[self.p,'Gate'])
    def change():
        d=self.app.activeModalWidget();boxes=d.findChildren(W.QComboBox);boxes[0].setCurrentText('虚线');boxes[1].setCurrentText('方块');boxes[2].setCurrentText('线性');d.findChild(W.QSpinBox).setValue(3);d.accept()
    C.QTimer.singleShot(30,change);ui.edit_style(w)
    k=(self.p,'Gate');self.wait(lambda:len(w.markers[k].points())>0);self.assertLessEqual(len(w.markers[k].points()),300)
    self.assertEqual(w.curves[k].opts['pen'].width(),3);self.assertEqual(w.channel_mode(k),'linear');self.assertTrue((np.diff(w.curves[k].xData)>0).all())
    def cfg():
        d=self.app.activeModalWidget()
        for x in d.findChildren(W.QCheckBox):x.setChecked(True)
        d.findChild(W.QLineEdit).setText('.4');d.findChild(W.QDialogButtonBox).button(W.QDialogButtonBox.StandardButton.Ok).click()
    C.QTimer.singleShot(20,cfg);ui.config_stats(w);self.assertEqual(w.threshold,.4)
    w.cursors.setChecked(True);w.lines[0][0].setValue(.08);w.lines[0][1].setValue(.9);w.measure()
    self.wait(lambda:w.stats_dialog is not None and w.stats_table.rowCount()==4)
    headers=[w.stats_table.horizontalHeaderItem(i).text() for i in range(w.stats_table.columnCount())]
    self.assertIn('正占空 (%)',headers);self.assertAlmostEqual(float(w.stats_table.item(3,headers.index('频率 (Hz)')).text()),10,places=3)
    self.assertIn('A = 0.08',w.stats_header.text());w.schedule_layout();w.flush_layout()
    doc=json.loads((self.path/'layout.current.json').read_text());self.assertEqual(doc['styles'][0]['Gate']['marker'],'方块');w.styles.clear();w.threshold=None;w.apply_layout(doc)
    self.assertEqual(w.threshold,.4);self.assertEqual(w.channel_mode(k),'linear')
