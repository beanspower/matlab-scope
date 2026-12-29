"""Actual painted Qt clipboard, A/B updates during real drag and late-simulation signals."""
import os,tempfile,time,sys,json,threading,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W,QtCore as C,QtGui as G
from PySide6.QtTest import QTest
from fastscope import gui
Qt=C.Qt

class H10(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.w=gui.ScopeWindow([]);self.w.resize(980,540);self.w.show()
 def tearDown(self):
    self.w.close();self.app.processEvents();self.w.stats_executor.shutdown(wait=True);self.w.executor.shutdown(wait=True);self.tmp.cleanup()
 def wait(self,fn,timeout=7):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        self.app.processEvents();QTest.qWait(10)
        if fn():return
    self.fail(self.w.stage+' | '+self.w.info.toPlainText())
 def manifest(self,count):
    (self.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':[f'V{i}' for i in range(count)]}]}))
 def prepare(self,n=2):
    self.manifest(n);t=np.linspace(0,1,10001);np.column_stack([t]+[np.sin(t*(i+1)*5) if i else t for i in range(n)]).astype('<f8').tofile(self.p/'g.bin');(self.p/'done').touch();self.w.open_run(self.p)
    self.wait(lambda:self.w.stage.startswith('已完成') and len(self.w.plots)==n and self.w.curves[str(self.p),'V0'].xData is not None)
 def test_viewport_clipboard_scrolled_and_floating(self):
    self.prepare(6);w=self.w;w.cursors.setChecked(True);w.y_cursors.setChecked(True);w.set_background('#102739')
    scroll=w.scroll.verticalScrollBar();self.assertGreater(scroll.maximum(),70);scroll.setValue(78);QTest.qWait(180);self.app.processEvents()
    outer=w.scroll.viewport();before=outer.grab().toImage();w.copy_plot(w.plots[1]);img=self.app.clipboard().image()
    def pixels(im):
        x=im.convertToFormat(G.QImage.Format.Format_RGB32);return np.frombuffer(x.constBits(),np.uint8,count=x.sizeInBytes()).copy()
    self.assertEqual(img.size(),before.size());np.testing.assert_array_equal(pixels(img),pixels(before))
    bg=G.QColor('#102739').rgb();self.assertNotEqual(img.pixel(img.width()//2,img.height()//2),0)
    color=pixels(img).reshape(-1,4)[:,:3];self.assertGreater(len(np.unique(color[::4],axis=0)),16)
    self.assertGreater(w.graphics.height(),img.height()/outer.devicePixelRatioF())
    w.mode.setCurrentIndex(3);self.wait(lambda:len(w.windows)==6);floating=w.windows[2].widget.viewport()
    w.copy_plot(w.windows[2].getPlotItem());self.assertEqual(self.app.clipboard().image().size(),floating.grab().toImage().size())
 def test_interval_while_dragging_final_and_cancel(self):
    self.prepare();w=self.w;w.cursors.setChecked(True);w.measure();self.wait(lambda:w.stats_table.rowCount()==2)
    ticks=[];timer=C.QTimer();timer.setInterval(8);timer.timeout.connect(lambda:ticks.append(1));timer.start()
    old=w.stats_header.text();w.activateWindow();w.graphics.setFocus();v=w.plots[0].getViewBox();view=v.scene().views()[0];vp=view.viewport()
    def pos(value):
        return view.mapFromScene(v.mapViewToScene(C.QPointF(value,sum(v.viewRange()[1])/2)))
    pt=pos(w.cursor[0]);QTest.mouseMove(vp,pt);QTest.qWait(30);QTest.mousePress(vp,Qt.MouseButton.LeftButton,pos=pt)
    fn=gui.interval_job;threads=[]
    def measured(*args):
        threads.append(threading.get_ident());time.sleep(.025);return fn(*args)
    with patch.object(gui,'interval_job',side_effect=measured):
        QTest.mouseMove(vp,pos(.24));QTest.qWait(50);QTest.mouseMove(vp,pos(.28))
        self.wait(lambda:w.stats_header.text()!=old);self.assertIn(f'A = {w.cursor[0]:.8g}',w.stats_header.text())
        for x in np.linspace(.30,.43,40):QTest.mouseMove(vp,pos(x))
        QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,pos=pos(.43))
        self.wait(lambda:f'A = {w.cursor[0]:.8g}' in w.stats_header.text() and w.stats_hint.text()=='随游标自动更新')
        min_col=[w.stats_table.horizontalHeaderItem(i).text() for i in range(w.stats_table.columnCount())].index('最小值')
        self.assertAlmostEqual(float(w.stats_table.item(0,min_col).text()),w.cursor[0],delta=.00011)
        self.assertTrue(threads);self.assertLess(len(threads),12);self.assertNotIn(threading.get_ident(),threads)
        w.lines[0][0].setValue(.12);w.stats_dialog.close();QTest.qWait(280);self.app.processEvents();self.assertFalse(w.stats_dialog.isVisible())
    timer.stop();self.assertGreater(len(ticks),5)
 def test_ticks_stage_late_manifest_and_completion(self):
    w=self.w;w.open_run(self.p);self.assertTrue(w.stage_bar.isVisible());self.wait(lambda:'等待记录清单' in w.stage)
    self.manifest(1);self.wait(lambda:'等待仿真首批数据' in w.stage);w.follow.setChecked(True);self.assertTrue(w.stage_bar.isVisible());self.assertEqual((w.stage_bar.minimum(),w.stage_bar.maximum()),(0,0))
    np.array([[0,.999997],[.01,.999998]],'<f8').tofile(self.p/'g.bin')
    self.wait(lambda:'实时' in w.stage);self.assertFalse(w.stage_bar.isVisible());(self.p/'done').touch();self.wait(lambda:'已完成' in w.stage)
    ax=w.plots[0].getAxis('left');self.assertEqual(ax.tickStrings([.999997,.999998,1.000001],1,1e-6),['1','',''])
    self.assertEqual(ax.tickStrings([-.0004,0.,.0004],1,1e-4),['0','',''])
    w.plots[0].setYRange(.999995,1.000006,padding=0);QTest.qWait(90);image=G.QImage(300,300,G.QImage.Format.Format_ARGB32);painter=G.QPainter(image)
    try:spec=ax.generateDrawSpecs(painter)
    finally:painter.end()
    texts=[s[2] for s in spec[2]];self.assertEqual(texts,['1'])
    _,orig=w.engine.runs[str(self.p)].raw('V0',0.,.01);np.testing.assert_array_equal(orig,[.999997,.999998])
