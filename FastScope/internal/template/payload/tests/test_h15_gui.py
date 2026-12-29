"""Real Qt trees + MATLAB owner pipe; never substitute preview wires for samples."""
import json,os,sys,time,tempfile,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow,OwnerWatch
from fastscope.h15_preview import valid_ports
class PreviewTest(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):s.tmp=tempfile.TemporaryDirectory();s.addCleanup(s.tmp.cleanup);s.d=Path(s.tmp.name);s.ws=[]
 def tearDown(s):
  for w in s.ws:s.close(w)
 def close(s,w):w.close();s.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True)
 def start(s,paths=(),**kw):
  w=ScopeWindow(paths,owned=True,ports=2,**kw);s.ws.append(w);w.show();return w
 def until(s,fn):
  end=time.monotonic()+10
  while time.monotonic()<end:
   s.app.processEvents();QTest.qWait(10)
   if fn():return
  s.fail('timed out: '+str([(w.stage,w.info.toPlainText()) for w in s.ws]))
 def record(s,scope,groups):
  p=s.d/scope;p.mkdir();ms=[]
  for i,ns in enumerate(groups):
   fn=f'{i}.bin';ms.append(dict(file=fn,names=ns));t=np.arange(100,dtype=float);np.column_stack([t]+[t+100*(i+1)+j for j in range(len(ns))]).astype('<f8').tofile(p/fn)
  (p/'manifest.json').write_text(json.dumps(dict(version=1,groups=ms)));(p/'done').touch();return str(p)
 def test_preview_owner_named_no_run_and_safe_transfer(s):
  b=s.d/'bridge';b.mkdir();(b/'layout.enabled').touch();w=s.start(preview_dir=b)
  watch=OwnerWatch(w);rd,wr=os.pipe();s.addCleanup(os.close,rd);s.addCleanup(os.close,wr)
  watch.previewRequested.connect(w.configure_preview);watch.switchRequested.connect(w.request_switch);watch.start(rd)
  def send(groups):os.write(wr,b'PREVIEW\t'+json.dumps({'ports':groups}).encode().hex().encode()+b'\n')
  send([['gh','gl'],['gate']]);s.until(lambda:(2,1,'gate') in w.preview.items)
  tree=w.tree;root=tree.topLevelItem(0);scope=root.child(0);s.assertEqual(tree.topLevelItemCount(),1);s.assertEqual(scope.childCount(),3)
  s.assertEqual([scope.child(i).text(0) for i in range(3)],['gh','gl','gate']);s.assertTrue(all(scope.child(i).text(3)=='等待仿真' for i in range(3)))
  gate=w.preview.items[2,1,'gate'];tree.click_item(gate,1);gate.setText(0,'Gate A');gate.setText(2,'drive')
  w.preview.change((2,1,'gate'),3,{'color':'#ff1122'});w.commit_layout()
  s.assertFalse(w.paths or w.keys or w.curves);s.assertFalse((b/'manifest.json').exists());s.assertTrue((b/'layout.current.json').exists())
  s.close(w);s.ws.remove(w);w=s.start(preview_dir=b);w.configure_preview({'ports':[['gh','gl'],['gate']]})
  gate=w.preview.items[2,1,'gate'];s.assertEqual(gate.text(0),'Gate A');s.assertFalse(w.tree.is_on(gate));s.assertEqual(gate.text(2),'drive')
  p=s.record('new',[['gh','gl'],['gate']]);w.request_switch(p,'-');s.until(lambda:w.view_ready)
  s.assertEqual(w.keys,[(p,'gh'),(p,'gl'),(p,'gate')]);s.assertFalse(w.preview.items);s.assertEqual(w.tree.items[p,'gate'].text(0),'Gate A')
  s.assertNotIn((p,'gate'),w.curves);s.assertEqual(w.styles[p,'gate']['color'],'#ff1122')
 def test_mixed_history_add_gate_rename_duplicate(s):
  p=s.record('old',[['gh'],['gl']]);w=s.start([p]);w.configure_preview({'ports':[['gh'],['gl']]});s.until(lambda:w.view_ready)
  w.configure_preview({'ports':[['gh'],['gl'],['gate']]});s.assertEqual(set(w.preview.items),{(3,1,'gate')})
  s.assertEqual(set(w.keys),{(p,'gh'),(p,'gl')});s.assertEqual(w.tree.nodes[p].childCount(),3);s.assertEqual(w.tree.topLevelItemCount(),1)
  s.assertNotIn((p,'gate'),w.curves);oldraw=w.engine.runs[p].nearest('gl',3)
  w.configure_preview({'ports':[['gh'],['gh'],['gate']]})
  s.assertEqual(set(w.preview.items),{(2,1,'gh'),(3,1,'gate')});s.assertNotIn((p,'gl'),w.tree.items)
  s.assertEqual(w.engine.runs[p].nearest('gl',3),oldraw);s.assertEqual(w.tree.items[p,'gh'].text(3),'上次录波')
  w.tree.click_item(w.preview.items[3,1,'gate'],1);w.preview.items[2,1,'gh'].setText(0,'upper2')
  p2=s.record('new',[['gh'],['gh'],['gate']]);w.request_switch(p2,'-');s.until(lambda:p2 in w.paths and w.view_ready)
  s.assertFalse(w.preview.items);s.assertEqual(w.tree.items[p2,'gh'].text(0),'gh');s.assertEqual(w.tree.items[p2,'gh [2]'].text(0),'upper2');s.assertNotIn((p2,'gate'),w.curves)
  s.assertTrue((Path(p)/'done').exists());s.assertNotIn((p2,'gl'),w.curves)
 def test_invalid_preview(s):
  w=s.start()
  for obj in (None,{'ports':[['x\n']]},{'ports':[['x']]*129}):s.assertIsNone(valid_ports(obj));w.configure_preview(obj)
  s.assertEqual([i.text(0) for i in w.preview.items.values()],[])
