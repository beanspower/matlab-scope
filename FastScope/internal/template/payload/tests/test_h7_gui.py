"""H7 Qt interactions with real views/menus, clipboard, worker calculator and layout sidecars."""
import json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
try:
    from PySide6 import QtCore,QtGui,QtWidgets as W,QtTest
    import numpy as np
    from fastscope.gui import ScopeWindow
except ImportError as e:raise unittest.SkipTest(str(e))
Qt=QtCore.Qt;QTest=QtTest.QTest

class NewTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=W.QApplication.instance() or W.QApplication([]);cls.app.setQuitOnLastWindowClosed(False)
    def runfile(self,folder):
        folder.mkdir();(folder/'done').touch();(folder/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['Vds','Id']}]}))
        t=np.linspace(0,1,1025);np.column_stack([t,t+2.,t*2]).astype('<f8').tofile(folder/'g.bin')
        return folder
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=self.runfile(Path(self.t.name)/'first')
        self.w=ScopeWindow();self.addCleanup(self.close);self.w.resize(1200,754);self.w.show();self.w.activateWindow()
    def close(self):
        self.w.close();self.app.processEvents();self.w.executor.shutdown(wait=True)
    def wait(self,fn):
        end=time.monotonic()+7
        while time.monotonic()<end:
            self.app.processEvents();QTest.qWait(14)
            if fn():return
        self.fail('timeout: '+self.w.info.toPlainText()+' | '+self.w.statusBar().currentMessage())
    def opened(self):
        self.w.open_run(self.p)
        self.wait(lambda:len(self.w.plots)==2 and not self.w.fit_pending and all(c.xData is not None for c in self.w.curves.values()))
    def test_context_palette_and_clipboard(self):
        self.opened();w=self.w;p=w.plots[0];v=p.getViewBox();vp=w.graphics.viewport()
        pt=w.graphics.mapFromScene(v.mapToScene(QtCore.QPointF(.54*v.width(),.48*v.height())))
        self.assertEqual(v.cursor().shape(),Qt.CursorShape.ArrowCursor)
        QTest.mouseClick(vp,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pt)
        self.wait(lambda: v.menu.isVisible());actions={a.text():a for a in v.menu.actions()}
        self.assertIn('区间统计\tM',actions);self.assertIn('复制可见波形区\tCtrl+C',actions)
        self.assertNotIn('区间测量',str(list(actions)))
        v.menu.setActiveAction(actions['X 游标及瞬时值\tX']);QTest.keyClick(v.menu,Qt.Key.Key_Return)
        self.wait(lambda:w.cursors.isChecked());self.assertEqual(w.lines[0][0].cursor().shape(),Qt.CursorShape.ArrowCursor)
        w.y_cursors.setChecked(True)
        palette=actions['波形背景'].menu();palette.actions()[1].trigger()
        self.assertEqual(w.background,'#f5f7fa');self.assertLess(v.band.pen().color().lightnessF(),.55)
        with patch.object(W.QColorDialog,'getColor',return_value=QtGui.QColor('#526141')):palette.actions()[2].trigger()
        self.assertEqual(w.background,'#526141');self.assertEqual(w.layout_data()['background'],'#526141')
        actions['复制可见波形区\tCtrl+C'].trigger();img=self.app.clipboard().image()
        self.assertFalse(img.isNull());ratio=img.width()/img.height();self.assertAlmostEqual(ratio,w.scroll.viewport().width()/w.scroll.viewport().height(),delta=.04)
        w.graphics.setFocus();QTest.mouseMove(vp,pt);self.app.clipboard().clear();QTest.keyClick(vp,Qt.Key.Key_C,Qt.KeyboardModifier.ControlModifier)
        self.wait(lambda:not self.app.clipboard().image().isNull())
        w.table.setCurrentCell(0,0);w.table.editItem(w.table.item(0,0));self.wait(lambda:isinstance(self.app.focusWidget(),W.QLineEdit))
        edit=self.app.focusWidget();edit.selectAll();QTest.keyClick(edit,Qt.Key.Key_C,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.app.clipboard().text(),'Vds');QTest.keyClick(edit,Qt.Key.Key_Escape)
        palette.actions()[0].trigger();self.assertEqual(w.background,'#18212b')
    def test_model_layout_and_calculator(self):
        w=self.w;(self.p/'layout.enabled').touch()
        initial={'format':'FastScopeLayout1','mode':1,'span':.05,'follow':False,'records':[{'Vds':[True,'prim','Voltage']}],'background':'#f5f7fa'}
        (self.p/'layout.initial.json').write_text(json.dumps(initial))
        self.opened();self.assertEqual(w.table.item(0,0).text(),'Voltage');self.assertEqual(w.background,'#f5f7fa')
        w.table.item(0,2).setText('input');w.y_cursors.setChecked(True)
        cur=self.p/'layout.current.json';self.wait(lambda:cur.exists() and json.loads(cur.read_text()).get('ycursor') is True)
        self.assertEqual(json.loads(cur.read_text())['records'][0]['Vds'],[True,'input','Voltage'])
        w.open_calc();dlg=w.calc_dialog;w.calc_filter.setText('volt');self.assertEqual(w.calc_list.count(),1)
        item=w.calc_list.item(0);w.calc_list.setCurrentItem(item);w.calc_list.itemDoubleClicked.emit(item);self.assertEqual(w.calc_expr.text(),'S1')
        w.calc_expr.setText('avg(S1)');QTest.mouseClick(w.calc_do,Qt.MouseButton.LeftButton);self.wait(lambda:w.calc_do.isEnabled() and '2.5' in w.calc_out.text())
        w.calc_expr.setText('S1 * S2');w.calc_name.setText('P');QTest.mouseClick(w.calc_do,Qt.MouseButton.LeftButton)
        self.wait(lambda:len(w.paths)==2 and ('P' in w.keys[-1]))
        derived=Path(w.keys[-1][0]);data=np.fromfile(derived/'group0.bin',dtype='<f8').reshape(-1,2)
        np.testing.assert_allclose(data[:,1],(data[:,0]+2)*data[:,0]*2,atol=1e-10)
        self.assertIn(w.keys[-1],w.curves)
        w.calc_expr.setText('S999 + 1');QTest.mouseClick(w.calc_do,Qt.MouseButton.LeftButton);self.wait(lambda:w.calc_do.isEnabled() and 'S999' in w.calc_out.text())
        w.set_background('#234567');self.wait(lambda:json.loads(cur.read_text())['background']=='#234567')
        disklayout=json.loads(cur.read_text());self.assertEqual(len(disklayout['records']),1);self.assertNotIn('P',disklayout['records'][0])
        self.assertNotIn(str(self.p),cur.read_text())
        other=self.runfile(Path(self.t.name)/'external');w.open_run(other);self.wait(lambda:len(w.paths)==3)
        w.set_background('#123456');QTest.qWait(120);self.assertEqual(json.loads(cur.read_text())['background'],'#234567')
        i=w.keys.index((str(derived),'P'));w.table.selectRow(i);w.remove_run()
        self.wait(lambda:not derived.exists());self.assertTrue((self.p/'g.bin').exists());self.assertTrue((other/'g.bin').exists())
        dlg.close()
