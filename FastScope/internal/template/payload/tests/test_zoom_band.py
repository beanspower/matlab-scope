"""Real offscreen Qt mouse gestures on linked FastScope plots (same vendor versions as bundled)."""
import json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
try:
    import numpy as np
    from PySide6 import QtCore,QtGui,QtWidgets as W,QtTest
    from fastscope.gui import ScopeWindow
except ImportError as e: raise unittest.SkipTest(str(e))
Qt=QtCore.Qt
QTest=QtTest.QTest


class ZoomBand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);(p/'done').touch()
        (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['Vds','Id']}]}))
        t=np.linspace(0.,1.,2049);np.column_stack([t,np.sin(8*np.pi*t),np.cos(8*np.pi*t)]).astype('<f8').tofile(p/'g.bin')
        self.w=ScopeWindow([p]);self.w.resize(1200,740);self.w.show()
        self.addCleanup(self.close)
        self.until(lambda:len(self.w.plots)==2 and not self.w.fit_pending and all(v.xData is not None for v in self.w.curves.values()))
        self.w.activateWindow();self.w.graphics.setFocus();self.flush()
    def close(self):
        self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True)
    def flush(self):
        self.app.processEvents();QTest.qWait(15);self.app.processEvents()
    def until(self,f):
        end=time.monotonic()+8
        while time.monotonic()<end:
            self.flush()
            if f():return
        self.fail('timed out: '+self.w.info.toPlainText())
    def point(self,v,rx,ry):
        return v.scene().views()[0].mapFromScene(v.mapToScene(QtCore.QPointF(v.width()*rx,v.height()*ry)))
    def begin(self,v,a,b,button=Qt.MouseButton.RightButton,item=None):
        self.vp=v.scene().views()[0].viewport();item=v if item is None else item
        self.p0=self.point(item,*a);self.p1=self.point(item,*b);self.btn=button
        QTest.mouseMove(self.vp,self.p0);self.flush()
        QTest.mousePress(self.vp,button,Qt.KeyboardModifier.NoModifier,self.p0);self.flush()
        QTest.mouseMove(self.vp,self.p0+(self.p1-self.p0)*.45);self.flush()
        QTest.mouseMove(self.vp,self.p1);self.flush()
    def release(self):
        QTest.mouseRelease(self.vp,self.btn,Qt.KeyboardModifier.NoModifier,self.p1);self.flush()
    def test_xy_band_pixels_linked_follow_reset(self):
        w=self.w;w.plots[0].setXRange(.2,.7,padding=0);w.follow.setChecked(True)
        self.until(lambda:abs(w._xlim()[0]-.5)<1e-6)
        v=w.plots[0].getViewBox();other=w.plots[1].getViewBox()
        initial=np.array(v.viewRange())
        view=v.scene().views()[0];before=view.viewport().grab().toImage()
        self.begin(v,(.21,.26),(.73,.75))
        self.assertTrue(v.dragging);self.assertTrue(v.band.isVisible());self.assertFalse(w.follow.isChecked())
        self.assertGreater(v.band.rect().height(),80);self.assertGreater(v.band.rect().width(),200)
        np.testing.assert_allclose(v.viewRange(),initial,atol=1e-7)
        during=view.viewport().grab().toImage()
        # Interior pixels turn cyan while dragging. This checks actual raster
        # output, not just whether a graphics item says that it's visible.
        gained=0
        for fx in (.30,.34,.38,.49,.57,.64):
            for fy in (.40,.46,.55,.63):
                pos=self.point(v,fx,fy)
                x=before.pixelColor(pos);y=during.pixelColor(pos)
                gained+=int(y.blue()>x.blue()+12 and y.green()>x.green()+12)
        self.assertGreater(gained,12)
        self.release()
        self.assertFalse(v.band.isVisible());new=np.array(v.viewRange())
        self.assertLess(np.ptp(new[0]),.68*np.ptp(initial[0]));self.assertLess(np.ptp(new[1]),.7*np.ptp(initial[1]))
        np.testing.assert_allclose(new[0],other.viewRange()[0],atol=.015)
        QTest.keyClick(view.viewport(),Qt.Key.Key_Home);self.until(lambda:abs(w._xlim()[0])<.001)
        self.assertGreater(np.ptp(v.viewRange()[1]),1.8)
    def test_axis_bands_real_drag(self):
        w=self.w;v=w.plots[1].getViewBox()
        v.setYRange(-3,3,padding=0);self.flush()
        for axis,i in (('bottom',0),('left',1)):
            ax=w.plots[1].getAxis(axis);view=v.scene().views()[0]
            initial=np.array(v.viewRange());before=view.viewport().grab().toImage()
            first,last=((.73,.50),(.22,.50)) if i==0 else ((.55,.22),(.55,.77))
            self.assertFalse(v.sceneBoundingRect().contains(view.mapToScene(self.point(ax,*first))))
            start=v.mapFromScene(view.mapToScene(self.point(ax,*first)))
            end=v.mapFromScene(view.mapToScene(self.point(ax,*last)))
            points=[v.mapToView(pt) for pt in (start,end)]
            expected=sorted(q.x() if i==0 else q.y() for q in points)
            self.begin(v,first,last,item=ax)
            self.assertTrue(v.band.isVisible());self.assertEqual(v.axis_lock,i)
            self.assertAlmostEqual(v.band.rect().height() if i==0 else v.band.rect().width(),
                                   v.height() if i==0 else v.width(),delta=.1)
            img=view.viewport().grab().toImage()
            gain=0
            for xx in (.35,.4,.45):
                for yy in (.35,.4,.45):
                    pt=self.point(v,xx,yy);c=img.pixelColor(pt);o=before.pixelColor(pt)
                    gain+=int(c.blue()>o.blue()+12)
            self.assertGreater(gain,5)
            self.release();self.assertFalse(v.band.isVisible())
            np.testing.assert_allclose(v.viewRange()[i],expected,atol=.015)
            np.testing.assert_allclose(v.viewRange()[1-i],initial[1-i],atol=1e-7)
        np.testing.assert_allclose(w._xlim(),v.viewRange()[0],atol=.015)

    def test_cancel_pan_menu_and_cursor(self):
        w=self.w;v=w.plots[1].getViewBox();view=v.scene().views()[0];pre=np.array(v.viewRange())
        self.begin(v,(.22,.31),(.62,.64));self.assertTrue(v.band.isVisible())
        QTest.keyClick(view.viewport(),Qt.Key.Key_Escape);self.flush();self.assertFalse(v.band.isVisible())
        self.release();np.testing.assert_allclose(pre,v.viewRange(),atol=1e-7)
        self.begin(v,(.20,.39),(.67,.393))
        self.release();np.testing.assert_allclose(pre,v.viewRange(),atol=1e-7)
        self.begin(v,(.24,.53),(.38,.59),Qt.MouseButton.LeftButton)
        self.assertFalse(v.band.isVisible());self.assertEqual(self.vp.cursor().shape(),Qt.CursorShape.ClosedHandCursor)
        self.release()
        self.assertNotEqual(self.vp.cursor().shape(),Qt.CursorShape.ClosedHandCursor)
        self.assertGreater(abs(v.viewRange()[0][0]-pre[0,0]),.02)
        self.assertAlmostEqual(np.ptp(pre[0]),np.ptp(v.viewRange()[0]),places=6)
        QTest.mouseClick(self.vp,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,self.point(v,.5,.5))
        self.flush();self.assertIsNotNone(self.app.activePopupWidget())
        self.app.activePopupWidget().close();self.flush()
        w.cursors.setChecked(True);self.flush();cursor=w.lines[1][0];previous=float(cursor.value())
        a=v.mapViewToScene(QtCore.QPointF(previous,0.));frac=v.mapFromScene(a).x()/v.width()
        self.begin(v,(frac,.55),(min(.92,frac+.15),.55),Qt.MouseButton.LeftButton);self.assertFalse(v.band.isVisible())
        self.release();self.assertNotAlmostEqual(previous,float(cursor.value()),places=4)

    def test_floating_middle_pan_wheel_and_frame(self):
        w=self.w;w.mode.setCurrentIndex(3);self.flush()
        self.assertEqual(len(w.windows),2)
        w.windows[0].activateWindow();v=w.plots[0].getViewBox()
        other=w.plots[1].getViewBox();view=w.windows[0].widget
        self.until(lambda:w.curves and all(c.xData is not None for c in w.curves.values()))
        old=np.array(v.viewRange())
        self.begin(v,(.25,.35),(.6,.7));self.assertTrue(v.band.isVisible());self.release()
        self.assertLess(np.ptp(v.viewRange()[0]),.5*np.ptp(old[0]));self.assertFalse(v.band.isVisible())
        pre=np.array(v.viewRange())
        self.begin(v,(.31,.53),(.45,.60),Qt.MouseButton.MiddleButton);self.release()
        self.assertAlmostEqual(np.ptp(v.viewRange()[0]),np.ptp(pre[0]),places=5)
        self.assertGreater(abs(v.viewRange()[0][0]-pre[0,0]),.02)
        self.assertEqual(v.state['mouseMode'],v.PanMode)
        vp=view.viewport();p=self.point(v,.45,.52);span=np.ptp(v.viewRange()[0])
        ev=QtGui.QWheelEvent(QtCore.QPointF(p),QtCore.QPointF(vp.mapToGlobal(p)),QtCore.QPoint(),QtCore.QPoint(0,120),
                             Qt.MouseButton.NoButton,Qt.KeyboardModifier.ControlModifier,Qt.ScrollPhase.ScrollUpdate,False)
        self.app.sendEvent(vp,ev);self.flush()
        self.assertLess(np.ptp(v.viewRange()[0]),span)
        np.testing.assert_allclose(other.viewRange()[0],v.viewRange()[0],atol=.012)
    def test_independent_y_cursor_native_drag(self):
        w=self.w;w.cursors.setChecked(True);w.y_cursors.setChecked(True);self.flush()
        self.assertTrue(w.cursors.isChecked())
        groups=list(w.y_pairs);first,second=groups
        v=w.y_pairs[first][0].getViewBox();other=w.y_pairs[second][0].getViewBox()
        a,b=w.y_pairs[first][1];c,d=w.y_pairs[second][1]
        before=np.array(v.viewRange());other_range=np.array(other.viewRange());va=float(a.value())
        self.assertAlmostEqual(va,before[1,0]+np.ptp(before[1])/3,places=6)
        self.assertAlmostEqual(b.value(),before[1,0]+2*np.ptp(before[1])/3,places=6)
        other_pair=(c.value(),d.value());x_pair=tuple(w.cursor)
        y=v.mapFromScene(v.mapViewToScene(QtCore.QPointF(np.mean(before[0]),va))).y()/v.height()
        # Hover the horizontal line away from both vertical cursor handles & labels.
        self.begin(v,(.52,y),(.51,y-.17),Qt.MouseButton.LeftButton);self.assertFalse(v.band.isVisible());self.release()
        self.assertGreater(a.value()-va,np.ptp(before[1])*.12)
        self.assertIn('ΔY=',b.label.format);self.assertIn('Y-A=',w.statusBar().currentMessage())
        self.assertEqual((c.value(),d.value()),other_pair);self.assertEqual(tuple(w.cursor),x_pair)
        np.testing.assert_allclose(v.viewRange(),before,atol=1e-7)
        np.testing.assert_allclose(other.viewRange(),other_range,atol=1e-7)
        w.cursors.setChecked(False);self.assertTrue(a.isVisible())
        w.y_cursors.setChecked(False);self.assertFalse(a.isVisible())
        w.mode.setCurrentIndex(2);w.table.item(0,2).setText('G');w.table.item(1,2).setText('G')
        w.y_cursors.setChecked(True);self.until(lambda: not w.y_pending)
        self.assertEqual(len(w.y_pairs),1)  # one pair per group, not per curve

    def test_hotkeys_and_text_entry(self):
        w=self.w;vp=w.graphics.viewport()
        for key,btn in ((Qt.Key.Key_X,w.cursors),(Qt.Key.Key_Y,w.y_cursors),(Qt.Key.Key_Space,w.follow)):
            initial=btn.isChecked();QTest.keyClick(vp,key);self.assertNotEqual(btn.isChecked(),initial)
            QTest.keyClick(vp,key);self.assertEqual(btn.isChecked(),initial)
        with patch.object(w,'measure') as m:
            QTest.keyClick(vp,Qt.Key.Key_M);m.assert_called_once()
        with patch.object(w,'fit_all') as f:
            QTest.keyClick(vp,Qt.Key.Key_F);QTest.keyClick(vp,Qt.Key.Key_Home);self.assertEqual(f.call_count,2)
        with patch.object(w,'choose_run') as op:
            QTest.keyClick(vp,Qt.Key.Key_O,Qt.KeyboardModifier.ControlModifier);op.assert_called_once()
        # H22 removes the manual layout menu/shortcuts; autosave remains.
        for key,method in ((Qt.Key.Key_S,'save_layout'),(Qt.Key.Key_L,'load_layout')):
            with patch.object(w,method) as fun:QTest.keyClick(vp,key,Qt.KeyboardModifier.ControlModifier);fun.assert_not_called()
        # A table delegate is an actual QLineEdit; letter/space goes into editor.
        w.table.setCurrentCell(0,0);w.table.editItem(w.table.item(0,0));self.flush()
        edit=self.app.focusWidget();self.assertIsInstance(edit,W.QLineEdit)
        edit.selectAll();QTest.keyClicks(edit,'XYM F');self.assertEqual(edit.text(),'XYM F')
        self.assertFalse(w.cursors.isChecked());self.assertFalse(w.y_cursors.isChecked());self.assertFalse(w.follow.isChecked())
        QTest.keyClick(edit,Qt.Key.Key_Escape);self.flush()
        self.assertTrue(w.span.isHidden())  # toolbar width editor retired in H11
        w.mode.setCurrentIndex(3);self.flush();flt=w.windows[0];flt.activateWindow();flt.widget.setFocus();self.flush()
        QTest.keyClick(flt.widget.viewport(),Qt.Key.Key_X);self.assertTrue(w.cursors.isChecked())
    def test_live_per_channel_nearest_worker(self):
        import threading
        w=self.w;calls=[];fn=w.engine.cursor_values
        def probe(keys,a,b):
            calls.append((threading.get_ident(),len(keys),a,b));return fn(keys,a,b)
        with patch.object(w.engine,'cursor_values',side_effect=probe),patch.object(w.engine,'measure',side_effect=AssertionError('live cursor must not scan the interval')):
            w.info.setPlainText('keep interval result')
            w.cursors.setChecked(True)
            # 120 position signals without draining the event loop coalesce
            # into one latest pair, rather than queuing 120 reads.
            for i in range(120):w.lines[0][0].setValue(.125+i*1e-7)
            w.lines[0][0].setValue(.125);w.lines[0][1].setValue(.1875)
            self.until(lambda:w.points.rowCount()==2 and 'B=0.1875s' in w.readout.title())
            self.assertLessEqual(len(calls),2);self.assertTrue(all(c[0]!=threading.get_ident() for c in calls))
            self.assertAlmostEqual(float(w.points.item(0,1).text()),0.,places=6)
            self.assertAlmostEqual(float(w.points.item(0,2).text()),-1.,places=6)
            self.assertAlmostEqual(float(w.points.item(0,3).text()),-1.,places=6)
            self.assertAlmostEqual(float(w.points.item(1,1).text()),-1.,places=6)
            self.assertIn('0.125',w.points.item(0,1).toolTip())
            self.assertEqual(w.info.toPlainText(),'keep interval result')
            w.table.item(1,0).setCheckState(Qt.CheckState.Unchecked);self.until(lambda:w.points.rowCount()==1)
            w.lines[0][1].setValue(1.2);self.until(lambda:'B=1.2s' in w.readout.title())
            with (Path(self.tmp.name)/'g.bin').open('ab') as f:np.array([1.2,42,71],dtype='<f8').tofile(f)
            QTest.qWait(300);self.assertNotEqual(w.points.item(0,2).text(),'42');w.refresh_once()
            self.until(lambda:w.points.item(0,2).text()=='42')
            w.cursors.setChecked(False);self.assertTrue(w.readout.isHidden())
