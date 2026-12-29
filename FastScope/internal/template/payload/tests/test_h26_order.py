"""H26: actual QGraphicsView drags show a line iff the order can change."""
from unittest.mock import patch
import unittest
import test_h22_order as base
from PySide6 import QtCore as C
from PySide6.QtTest import QTest
from fastscope import h22_order as order
Qt=C.Qt


class NoopSlots(unittest.TestCase):
    # Reuse H22's real recordings/ScopeWindow setup without rerunning its cases.
    setUpClass=classmethod(base.Order.setUpClass.__func__)
    start,setUp,close,tearDown=base.Order.start,base.Order.setUp,base.Order.close,base.Order.tearDown
    seq,pos=base.Order.seq,base.Order.pos

    def pt(self,g,f):
        r=self.w.group_plots[g].sceneBoundingRect()
        return self.w.graphics.mapFromScene(C.QPointF(r.center().x(),r.top()+r.height()*f))

    def test_noop_marker_clears_and_release_no_write(self):
        w=self.w;vp=w.graphics.viewport();w.activateWindow();vp.setFocus();QTest.qWait(30)
        samples=(('AAA',('D',.8)),('B',('D',.8)),('D',('AAA',.1)))
        initial=self.seq()
        for group,(other,frac) in samples:
            h=w.group_plots[group].group_header
            for near in (.1,.9):
                with self.subTest(group=group,near=near),patch.object(w,'commit_layout') as save:
                    QTest.mousePress(vp,Qt.LeftButton,pos=self.pos(group))
                    far=self.pt(other,frac);QTest.mouseMove(vp,far);QTest.qWait(10)
                    frame,line=h.overlay;self.assertTrue(line.isVisible());old=line.line().center()
                    p=self.pt(group,near);QTest.mouseMove(vp,p);QTest.qWait(10)
                    self.assertTrue(frame.isVisible());self.assertFalse(line.isVisible())
                    # Check the previous orange line is gone from the rendered viewport,
                    # not just cleared when the button is released.
                    image=vp.grab().toImage();x,y=w.graphics.mapFromScene(old).toTuple()
                    scale=image.devicePixelRatio()
                    colors=[image.pixelColor(round(x*scale),round(y*scale)+dy).name() for dy in range(-2,3)]
                    self.assertNotIn('#ffae29',colors)
                    QTest.mouseRelease(vp,Qt.LeftButton,pos=p);self.app.processEvents()
                    self.assertEqual(self.seq(),initial);save.assert_not_called();self.assertFalse(h.overlay)

    def test_hidden_members_do_not_turn_noop_into_move(self):
        w=self.w;vp=w.graphics.viewport();w.activateWindow();vp.setFocus();QTest.qWait(30)
        w.table.item(2,0).setCheckState(Qt.CheckState.Unchecked)
        self.app.processEvents();self.assertEqual(self.seq(),['AAA','B','D'])
        initial=order.serial(w);self.assertEqual(initial,['AAA','B','C','D'])
        h=w.group_plots['B'].group_header
        with patch.object(w,'commit_layout',wraps=w.commit_layout) as save:
            QTest.mousePress(vp,Qt.LeftButton,pos=self.pos('B'))
            edge=self.pt('D',.15);QTest.mouseMove(vp,edge)
            self.assertFalse(h.overlay[1].isVisible());QTest.mouseRelease(vp,Qt.LeftButton,pos=edge)
            save.assert_not_called();self.assertEqual(order.serial(w),initial)
            QTest.mousePress(vp,Qt.LeftButton,pos=self.pos('B'))
            edge=self.pt('D',.85);QTest.mouseMove(vp,edge)
            self.assertTrue(h.overlay[1].isVisible());QTest.mouseRelease(vp,Qt.LeftButton,pos=edge)
            save.assert_called_once();self.assertEqual(self.seq(),['AAA','D','B'])
            self.assertEqual(order.serial(w),['AAA','C','D','B'])

    def test_single_group_never_has_drop_marker(self):
        w=self.w;vp=w.graphics.viewport();w.activateWindow();vp.setFocus();QTest.qWait(30)
        for i in (1,2,3):w.table.item(i,0).setCheckState(Qt.CheckState.Unchecked)
        self.app.processEvents();h=w.group_plots['AAA'].group_header
        with patch.object(w,'commit_layout') as save:
            QTest.mousePress(vp,Qt.LeftButton,pos=self.pos('AAA'))
            for f in (.1,.9,.1):
                p=self.pt('AAA',f);QTest.mouseMove(vp,p);QTest.qWait(10)
                self.assertTrue(h.overlay[0].isVisible());self.assertFalse(h.overlay[1].isVisible())
            QTest.mouseRelease(vp,Qt.LeftButton,pos=p)
            self.assertFalse(h.overlay);save.assert_not_called();self.assertEqual(self.seq(),['AAA'])

if __name__=='__main__':unittest.main()
