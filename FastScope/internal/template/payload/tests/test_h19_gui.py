"""H19 owner preview identity and explicit owned maximization."""
import os,sys,time,json,tempfile,unittest,uuid
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W,QtCore as C
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow,OwnerWatch
class Test(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):
  s.t=tempfile.TemporaryDirectory();s.p=Path(s.t.name);s.path=str(s.p);s.ws=[];s.id=str(uuid.uuid4());s.groups=[dict(file='g0',names=['gh','gl'],displayNames=['gh','gl'],connected=True),dict(file='g1',names=['gate','gate2'],displayNames=['gate','gate2'],connected=True)]
  (s.p/'manifest.json').write_text(json.dumps(dict(version=1,run_id=s.id,groups=s.groups)))
  for g in s.groups:(s.p/g['file']).touch()
  (s.p/'layout.enabled').touch()
 def start(s,run=False,**opts):
  w=ScopeWindow([s.p] if run else [],owned=True,ports=2,**opts);s.ws.append(w);w.show_owned();return w
 def close(s,w):
  w.close();s.app.processEvents();w.executor.shutdown(wait=True);w.stats_executor.shutdown(wait=True);s.ws.remove(w)
 def tearDown(s):
  for w in list(s.ws):s.close(w)
  s.t.cleanup()
 def wait(s,fn):
  deadline=time.monotonic()+10
  while time.monotonic()<deadline:
   s.app.processEvents();QTest.qWait(15)
   if fn():return
  s.fail(str([(w.stage,w.info.toPlainText()) for w in s.ws]))
 def samples(s):
  a=np.arange(40.)
  for i,g in enumerate(s.groups):np.c_[a*.1,a+i,a+i+1].astype('<f8').tofile(s.p/g['file'])
 def message(s,w,ports,flags=None,rid=None):
  d=dict(ports=ports)
  if flags is not None:d['capture']=dict(run_id=rid or s.id,unchanged=flags)
  w.configure_preview(d)
 def test_actual_stop_preview_close_reopen_with_width_and_rewire(s):
  w=s.start();rd,wr=os.pipe();s.addCleanup(os.close,rd);s.addCleanup(os.close,wr);ow=OwnerWatch(w);ow.previewRequested.connect(w.configure_preview);ow.switchRequested.connect(w.request_switch);ow.start(rd)
  unknown=[['未命名信号 (P1)'],['未命名信号 (P2)']]
  def preview(flags,rid=None):
   obj=dict(ports=unknown,capture=dict(run_id=rid or s.id,unchanged=flags));os.write(wr,b'PREVIEW\t'+json.dumps(obj).encode().hex().encode()+b'\n')
  w.configure_preview(dict(ports=unknown));s.assertEqual(len(w.preview.items),2)
  os.write(wr,('SWITCH\t-\t'+s.path.encode().hex()+'\n').encode());s.wait(lambda:'等待仿真首批数据' in w.stage)
  s.samples();s.wait(lambda:w.view_ready);s.assertEqual(len(w.curves),4)
  w.tree.items[s.path,'gh'].setText(0,'Custom GH');w.tree.items[s.path,'gh'].setText(2,'driver')
  (s.p/'done').touch();preview([True,True]);s.wait(lambda:w.preview.attested(s.path)==(True,True));s.assertEqual(len(w.curves),4);s.assertEqual(w.tree.items[s.path,'gh'].text(0),'Custom GH');s.assertFalse(w.preview.items)
  w.refresh_once();s.wait(lambda:w.run_done.get(s.path));s.assertEqual(w.counts[s.path],(40,40))
  s.close(w);w=s.start(run=True);s.message(w,unknown,[True,True]);s.wait(lambda:w.view_ready)
  s.assertEqual(len(w.curves),4);s.assertFalse(w.preview.items);s.assertEqual(w.tree.items[s.path,'gh'].text(0),'Custom GH')
  s.message(w,unknown,[True,False]);s.assertEqual(set(w.curves),{(s.path,'gh'),(s.path,'gl')});s.assertEqual(set(w.preview.items),{(2,1,unknown[1][0])})
  s.message(w,[[],['rewired']],[False,False]);s.assertFalse(w.curves);s.assertEqual(set(w.preview.items),{(2,1,'rewired')})
  h=w.open_full_history();s.wait(lambda:h.view_ready);s.assertEqual([h.tree.items[k].text(0) for k in h.keys],['gh','gl','gate','gate2'])
 def test_invalid_provenance_and_same_static_name_rewire(s):
  s.samples();(s.p/'done').touch();w=s.start(run=True);s.wait(lambda:w.view_ready)
  s.message(w,[['gh','gl'],['gate','gate2']],[True,True],'wrong-run');s.assertFalse(w.curves)
  s.message(w,[['gh','gl'],['gate','gate2']],[True,False]);s.assertEqual(len(w.curves),2);s.assertEqual(len(w.preview.items),2)
  w.configure_preview(dict(ports=[['gh','gl'],['gate','gate2']],capture=dict(run_id=s.id,unchanged=[1,1])));s.assertFalse(w.curves)
 def test_maximized_on_owned_show_not_automatic_switch(s):
  s.samples();w=s.start();s.assertTrue(w.isMaximized())
  w.showNormal();w.resize(460,330);w.request_switch(s.path,'-');s.wait(lambda:w.view_ready);s.assertFalse(w.isMaximized())
  rd,wr=os.pipe();s.addCleanup(os.close,rd);s.addCleanup(os.close,wr);ow=OwnerWatch(w);ow.showRequested.connect(w.show_owned);ow.start(rd);os.write(wr,b'SHOW\n');s.wait(w.isMaximized)
  conf=w.layout_data();conf['size']=[400,300];w.apply_layout(conf);s.assertTrue(w.isMaximized())
  w.showMinimized();os.write(wr,b'SHOW\n');s.wait(lambda:w.isMaximized() and not w.isMinimized())
  s.close(w);w=s.start(run=True);s.wait(lambda:w.view_ready);s.assertTrue(w.isMaximized());h=w.open_full_history();s.wait(lambda:h.view_ready);s.assertFalse(h.isMaximized())
 def test_preview_after_switch_waits_for_new_manifest(s):
  s.samples();w=s.start(run=True);s.wait(lambda:w.view_ready)
  w.tree.items[s.path,'gh'].setText(0,'Kept alias')
  new=s.p/'next';new.mkdir();newid=str(uuid.uuid4())
  for g in s.groups:(new/g['file']).write_bytes((s.p/g['file']).read_bytes())
  (new/'manifest.json').write_text(json.dumps(dict(version=1,run_id=newid,groups=s.groups)))
  w.request_switch(str(new),'-')
  obj=dict(ports=[['未命名信号 (P1)'],['未命名信号 (P2)']],capture=dict(run_id=newid,unchanged=[True,True]))
  w.configure_preview(obj);s.assertEqual(w.tree.items[s.path,'gh'].text(0),'Kept alias');s.assertEqual(len(w.curves),4)
  s.wait(lambda:str(new) in w.paths and w.preview.attested(str(new))==(True,True) and w.view_ready)
  s.assertEqual(w.tree.items[str(new),'gh'].text(0),'Kept alias');s.assertEqual(len(w.curves),4);s.assertFalse(w.preview.items)
