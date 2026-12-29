"""Through a real QGraphicsView: feedback pixels, hit targets, menus and persistence."""
import unittest,os
import test_h22_order as base
from unittest.mock import patch
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
from fastscope import h22_order as order
Qt=C.Qt
class Feedback(base.Order):
 def test_feedback_first_last_mid_escape(self):
    w=self.w;vp=w.graphics.viewport();w.activateWindow();vp.setFocus();QTest.qWait(30)
    h=w.group_plots['B'].group_header;a=self.pos('B')
    def pt(g,frac):
        r=w.group_plots[g].sceneBoundingRect();return w.graphics.mapFromScene(C.QPointF(r.center().x(),r.top()+r.height()*frac))
    def press():QTest.mousePress(vp,Qt.LeftButton,pos=a)
    press()
    self.assertEqual(len(h.overlay),2);self.assertFalse(h.overlay[1].isVisible())
    for k,f,expected in [('AAA',.1,0),('C',.95,3),('D',.95,4)]:
        b=pt(k,f);QTest.mouseMove(vp,b);QTest.qWait(15)
        frame,line=h.overlay;self.assertTrue(line.isVisible());self.assertGreater(frame.rect().width(),vp.width()*.65)
        pos=w.graphics.mapToScene(b);self.assertEqual(order.slot(h.rows(),pos)[0],expected)
        l=line.line();self.assertGreater(l.length(),vp.width()*.65)
        pic=vp.grab().toImage();ratio=pic.devicePixelRatio();x,y=w.graphics.mapFromScene(l.center()).toTuple()
        ys=[round(y*ratio)+off for off in range(-3,4)];rgb=[pic.pixelColor(round(x*ratio),v).name() for v in ys]
        self.assertIn('#ffae29',rgb)
        fc=w.graphics.mapFromScene(frame.rect().topLeft()+C.QPointF(frame.rect().width()*.6,0));fx,fy=fc.toTuple()
        self.assertIn('#419eff',[pic.pixelColor(round(fx*ratio),round(fy*ratio)+off).name() for off in range(-3,4)])
    QTest.keyClick(vp,Qt.Key_Escape);QTest.mouseRelease(vp,Qt.LeftButton,pos=b)
    self.assertFalse(h.overlay);self.assertEqual(self.seq(),['AAA','B','C','D'])
    press();b=pt('D',.9);QTest.mouseMove(vp,b);QTest.mouseRelease(vp,Qt.LeftButton,pos=b)
    self.app.processEvents();self.assertFalse(h.overlay);self.assertEqual(self.seq(),['AAA','C','D','B'])
 def test_menu_paths_dialog_cancel_apply(self):
    w=self.w;vp=w.graphics.viewport();b=self.pos('B');w.activateWindow();vp.setFocus();QTest.qWait(20)
    with patch.object(order,'dialog') as fun:
        QTest.mouseClick(vp,Qt.RightButton,pos=b);QTest.qWait(20);menu=W.QApplication.activePopupWidget();self.assertIsInstance(menu,W.QMenu)
        action=next(a for a in menu.actions() if a.text()=='组排序…');menu.hide();action.trigger();self.assertEqual(fun.call_args.args,(w,'B'))
        vb=w.group_plots['C'].getViewBox()
        action=next(a for a in vb.menu.actions() if a.text()=='组排序…');action.trigger();self.assertEqual(fun.call_args.args,(w,'C'))
    def change(ok):
        def act():
            d=W.QApplication.activeModalWidget()
            lst=d.findChild(W.QListWidget);buttons=d.findChildren(W.QPushButton)
            lst.setCurrentRow(2);next(b for b in buttons if b.text().startswith('↑')).click()
            d.accept() if ok else d.reject()
        C.QTimer.singleShot(20,act);order.dialog(w,'C')
    change(False);self.assertEqual(self.seq(),['AAA','B','C','D'])
    w.plots[0].setXRange(.2,.45,padding=0);w.group_plots['C'].setYRange(1,2,padding=0);curves=dict(w.curves)
    change(True);self.assertEqual(self.seq(),['AAA','C','B','D']);self.assertEqual(w.curves,curves)
    self.assertAlmostEqual(w._xlim()[0],.2);self.assertEqual(tuple(w.group_plots['C'].viewRange()[1]),(1,2))
    self.close();self.w=self.start();self.assertEqual(self.seq(),['AAA','C','B','D'])
if __name__=='__main__':
 unittest.main()
