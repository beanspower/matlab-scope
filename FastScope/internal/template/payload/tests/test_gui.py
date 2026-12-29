"""Qt offscreen smoke test; from repo root: python -m unittest discover -s tests -p test_gui.py"""
import os,sys,time,tempfile,json,unittest
from pathlib import Path
from unittest import mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
try:
    import numpy as np
    from PySide6 import QtWidgets as W,QtCore
    import pyqtgraph as pg
    from fastscope.gui import ScopeWindow
except ImportError as exc:
    raise unittest.SkipTest('Install viewer/requirements.txt for GUI integration: '+str(exc))


class GuiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=W.QApplication.instance() or W.QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait(self,pred):
        until=time.monotonic()+10
        while time.monotonic()<until:
            self.app.processEvents()
            if pred(): return
            time.sleep(.01)
        self.fail('GUI timed out: '+self.w.info.toPlainText()+' | '+self.w.statusBar().currentMessage())

    def data(self,p):
        p.mkdir(); names=['Vds','Id','Gate','Vout']
        (p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':names}]}))
        t=np.arange(10000)*1e-5
        np.column_stack([t,np.sin(t*2*np.pi*100),np.cos(t*2*np.pi*100),t>0.05,t]).astype('<f8').tofile(p/'g.bin')
        return str(p)

    def test_scope(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.data(Path(d)/'run1'); q=self.data(Path(d)/'run2'); (Path(q)/'done').touch()
            self.w=w=ScopeWindow([p]); w.show()
            try:
                self.wait(lambda:len(w.curves)==4 and w.curves[p,'Vds'].xData is not None)
                self.assertFalse(w.follow.isChecked());w.follow.setChecked(True);self.assertEqual(len(w.plots),4)
                # Append a finite sample and observe live time axis actually move.
                with open(Path(p)/'g.bin','ab') as f: np.array([.1001,2,3,1,1],'<f8').tofile(f)
                self.wait(lambda:abs(w._xlim()[1]-.1001)<1e-8)
                w.fit_all()
                self.wait(lambda:not w.fit_pending)
                w.plots[0].setXRange(.01,.07,padding=0)
                self.wait(lambda:abs(w.plots[1].viewRange()[0][0]-.01)<.001)
                w.mode.setCurrentIndex(0);self.assertEqual(len(w.plots),1)
                w.mode.setCurrentIndex(2);w.table.item(1,2).setText('1');self.assertEqual(len(w.plots),3)
                w.table.item(0,0).setText('Vds (V)');layout=w.layout_data()
                w.mode.setCurrentIndex(3);self.assertEqual(len(w.windows),4)
                w.windows[-1].close();self.wait(lambda:len(w.visible())==3)
                w.apply_layout(layout);self.assertEqual(len(w.visible()),4);self.assertEqual(w.label((p,'Vds')),'R1 · Vds (V)')
                w.open_run(q); self.wait(lambda:len(w.paths)==2 and len(w.curves)==8 and not w.fit_pending)
                w.cursors.setChecked(True)
                w.lines[0][0].setValue(.01);w.lines[0][1].setValue(.08)
                self.assertAlmostEqual(w.lines[1][0].value(),.01)
                w.measure();self.wait(lambda:'RMS' in w.info.toPlainText())
                w.table.selectRow(0)
                with mock.patch.object(W.QInputDialog,'getText',return_value=('0',True)):w.request_analysis('frequency')
                self.wait(lambda:'100 Hz' in w.info.toPlainText())
                with mock.patch('fastscope.h12_ui.fft_dialog',return_value=((p,'Vds'),.01,.08,{'window':'hann','remove_dc':True})):w.request_analysis('fft')
                self.wait(lambda:len(w.result_windows)==1)
                with mock.patch.object(W.QInputDialog,'getItem',side_effect=[('2: R1 · Id',True),('*',True)]):
                    w.request_analysis('arithmetic')
                self.wait(lambda:len(w.result_windows)==2)
                csv=Path(d)/'raw.csv'
                with mock.patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(csv),'CSV')):
                    w.request_analysis('csv')
                self.wait(lambda:'已导出' in w.info.toPlainText())
                self.assertGreater(len(csv.read_text(encoding='utf-8-sig').splitlines()),6000)
                self.assertIn('time_s,Vds',csv.read_text(encoding='utf-8-sig').splitlines()[0])
                w.table.selectRow(4);w.remove_run();self.wait(lambda:w.future is None or w.job not in ('close','open'))
                self.assertEqual(list(w.paths),[p])
            finally:
                w.close();self.app.processEvents();w.executor.shutdown(wait=True)
