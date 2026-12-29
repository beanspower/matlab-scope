"""H23 X readout header filter: real Qt input, search, persisted empty/all and stale snapshots."""
import unittest
import test_h21_measure as base
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
from fastscope import h21_measure as mx
Qt=C.Qt


class Filter(unittest.TestCase):
    setUpClass=classmethod(base.Measure.setUpClass.__func__)
    setUp=base.Measure.setUp
    tearDown=base.Measure.tearDown
    close=base.Measure.close
    mk=base.Measure.mk
    w=base.Measure.w
    wait=base.Measure.wait

    def popup(self,w):
        h=w.points.horizontalHeader();b=h.pick
        self.assertTrue(h.isVisible() and b.isVisible())
        self.assertIs(b.parentWidget(),h.viewport())
        self.assertLessEqual(b.geometry().right(),h.sectionViewportPosition(0)+h.sectionSize(0))
        QTest.mouseClick(b,Qt.MouseButton.LeftButton)
        self.wait(lambda:h.popup is not None and h.popup.isVisible())
        menu=h.popup
        return menu,menu.findChild(W.QListWidget),menu.findChild(W.QLineEdit)

    def push(self,m,label):
        QTest.mouseClick(next(b for b in m.findChildren(W.QPushButton) if b.text()==label),Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def test_search_cancel_partial_empty_reopen(self):
        p=self.mk('channels',names=('Vout','Iout','VBUS'));w=self.w(p)
        self.assertFalse(any(b.text()=='选择读数信号…' for b in w.findChildren(W.QPushButton)))
        w.cursors.setChecked(True);self.wait(lambda:w.points.rowCount()==3)
        visible=tuple(w.visible());stats=mx.selected(w,'stats')
        m,opts,f=self.popup(w);QTest.keyClicks(f,'VoUt')
        self.assertEqual([i for i in range(3) if not opts.item(i).isHidden()],[0])
        self.push(m,'清空匹配项');self.push(m,'取消')
        self.assertIsNone(w.measure_choices['x'])
        m,opts,f=self.popup(w);self.push(m,'清空');QTest.keyClicks(f,'out');self.push(m,'全选匹配项');self.push(m,'确定')
        self.wait(lambda:w.points.rowCount()==2)
        self.assertEqual(mx.selected(w,'x'),((p,'Vout'),(p,'Iout')))
        self.assertEqual(tuple(w.visible()),visible);self.assertEqual(mx.selected(w,'stats'),stats)
        m,opts,f=self.popup(w);self.push(m,'清空');self.push(m,'确定')
        self.wait(lambda:w.points.rowCount()==0);self.assertEqual(mx.selected(w,'x'),())
        self.close(w);self.ws.remove(w);w=self.w(p);w.cursors.setChecked(True)
        self.assertEqual(w.layout_data()['measure_selection']['x'],[])
        m,opts,f=self.popup(w);self.assertEqual(opts.count(),3)
        self.push(m,'全选');self.push(m,'确定');self.wait(lambda:w.points.rowCount()==3)
        self.assertEqual(mx.selected(w,'stats'),stats);self.assertEqual(tuple(w.visible()),visible)

    def test_pending_popup_does_not_write_stale_run(self):
        w=self.w(self.mk('first'));w.cursors.setChecked(True);self.wait(lambda:w.points.rowCount()==3)
        m,opts,f=self.popup(w);self.push(m,'清空');dst=self.mk('next',names=('other','x','y'))
        w.request_switch(dst,'-');self.wait(lambda:dst in w.paths and w.view_ready)
        self.push(m,'确定')
        self.assertEqual(len(mx.selected(w,'x')),3);self.assertIsNone(w.measure_choices['x'])

if __name__=='__main__':unittest.main()
