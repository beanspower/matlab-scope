"""H24 readout header: no native text beneath the visible filter toolbutton.

Run separately at QT_SCALE_FACTOR=1,1.25,1.5,2.  Set
H24_READOUT_SCREENSHOTS to an existing temporary directory to collect before
(simulated H23 header text) and after screenshots and verify a visual change.
"""
import os
from pathlib import Path
import unittest
import test_h21_measure as base
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtTest import QTest

Qt=C.Qt


class ReadoutHeaderRegression(unittest.TestCase):
    setUpClass=classmethod(base.Measure.setUpClass.__func__)
    setUp=base.Measure.setUp
    tearDown=base.Measure.tearDown
    close=base.Measure.close
    mk=base.Measure.mk
    w=base.Measure.w
    wait=base.Measure.wait

    def test_single_text_painter_at_short_readout_with_many_channels(self):
        old_style=self.app.style().objectName()
        old_font=self.app.font()
        screenshots=os.environ.get('H24_READOUT_SCREENSHOTS')
        try:
            if screenshots:
                self.app.setFont(G.QFont('Noto Sans CJK SC',9))
            for style in ('Fusion','Windows'):
                if style not in W.QStyleFactory.keys():continue
                with self.subTest(style=style, scale=os.environ.get('QT_SCALE_FACTOR','1')):
                    self.app.setStyle(style)
                    w=self.w(self.mk(style,tuple('通道%d'%i for i in range(1,24))))
                    w.cursors.setChecked(True)
                    self.wait(lambda:w.points.rowCount()==23)
                    w.side_split.setSizes([400,120])
                    self.app.processEvents()
                    header=w.points.horizontalHeader()
                    QTest.mouseMove(w.points.viewport(),C.QPoint(12,12))
                    self.app.processEvents()
                    # The original title is still accessible, but no native
                    # DisplayRole text may be drawn under the button.
                    model=w.points.model()
                    self.assertEqual(model.headerData(0,Qt.Orientation.Horizontal,Qt.ItemDataRole.DisplayRole),'')
                    self.assertEqual(model.headerData(0,Qt.Orientation.Horizontal,Qt.ItemDataRole.AccessibleTextRole),'通道')
                    self.assertEqual([w.points.horizontalHeaderItem(i).text() for i in (1,2,3)],['A 值','B 值','B−A'])
                    self.assertEqual(header.pick.text(),'通道 ▾')
                    self.assertIn('通道',header.pick.accessibleName())
                    self.assertTrue(header.pick.isVisible())
                    self.assertTrue(header.pick.isEnabled())
                    self.assertEqual(header.pick.parentWidget(),header.viewport())
                    self.assertGreater(header.pick.width(),0)
                    self.assertLess(header.pick.geometry().right(),header.sectionViewportPosition(0)+header.sectionSize(0))
                    rows=[w.points.visualItemRect(w.points.item(i,0)) for i in range(23)]
                    self.assertTrue(all(a.bottom()<b.top() for a,b in zip(rows,rows[1:])))
                    if screenshots:
                        prefix=Path(screenshots)/('readout-'+style+'-'+str(w.points.devicePixelRatioF()))
                        fixed=header.grab().toImage()
                        self.assertTrue(w.points.grab().save(str(prefix)+'-fixed.png'))
                        w.points.horizontalHeaderItem(0).setText('通道')
                        self.app.processEvents()
                        duplicate=header.grab().toImage()
                        self.assertTrue(w.points.grab().save(str(prefix)+'-h23.png'))
                        self.assertNotEqual(fixed,duplicate)
                        w.points.horizontalHeaderItem(0).setText('')
                        self.app.processEvents()
                        self.assertEqual(fixed,header.grab().toImage())
                    # The visible header remains the actual clickable control.
                    QTest.mouseClick(header.pick,Qt.MouseButton.LeftButton)
                    self.wait(lambda:header.popup is not None and header.popup.isVisible())
                    self.assertEqual(header.popup.findChild(W.QListWidget).count(),23)
                    header.popup.close()
                    self.close(w);self.ws.remove(w)
        finally:
            self.app.setStyle(old_style)
            self.app.setFont(old_font)


if __name__=='__main__':unittest.main()
