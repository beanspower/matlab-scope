"""H13: Qt state, independent owned viewers over real pipes, and lazy all-channel views."""
import unittest,os,time,json,tempfile,sys,uuid,subprocess
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
from fastscope.gui import ScopeWindow,OwnerWatch
import numpy as np
from PySide6 import QtCore as C,QtWidgets as W
from PySide6.QtTest import QTest
def data(p,n):
 p.mkdir();gs=[];t=np.linspace(0,1,4096)
 for i in range(0,n,4):
  f='g%d.bin'%i;ns=['C%02d'%j for j in range(i,min(i+4,n))];gs.append(dict(names=ns,file=f));np.column_stack([t]+[t+j for j in range(i,i+len(ns))]).astype('<f8').tofile(p/f)
 (p/'manifest.json').write_text(json.dumps(dict(version=1,groups=gs)));(p/'done').touch()
def child():
 path,tk,fp=sys.argv[2:];fp=Path(fp);app=W.QApplication([]);w=ScopeWindow([path],owned=True,token=tk);w.show()
 watch=OwnerWatch(w);watch.switchRequested.connect(w.request_switch);watch.closed.connect(w.close);watch.start()
 def query():
  if not fp.is_file():return
  req=json.loads(fp.read_text());fp.unlink();name=req[0]
  if name=='sync':w.sync.setChecked(req[1])
  if name=='x':w.manual();w.plots[0].setXRange(*req[1],padding=0)
  if name=='add':w.open_run(req[1])
  if name=='y':w.plots[0].setYRange(*req[1],padding=0)
  reply=[list(w.paths),w._xlim(),w.plots[0].viewRange()[1] if w.plots else [],w.view_ready,w.token,w.sync.isChecked()]
  temp=fp.with_suffix('.tmp');temp.write_text(json.dumps(reply));temp.replace(fp.with_suffix('.out'))
 t=C.QTimer();t.timeout.connect(query);t.start(30);return app.exec()
class Test(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
 def test_process_sync_switch_and_compare(self):
  r=[self.d/str(i) for i in range(5)]
  for p in r:data(p,2)
  t=uuid.uuid4().hex;new=uuid.uuid4().hex;procs=[];controls=[]
  def clean():
   for p in procs:
    try:p.stdin.close();p.wait(timeout=4)
    except Exception:p.kill();p.wait()
  self.addCleanup(clean)
  for i in range(2):
   fp=self.d/('cmd%d'%i);controls.append(fp)
   procs.append(subprocess.Popen([sys.executable,'-B',__file__,'child',str(r[i]),t,str(fp)],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL))
  def cmd(i,*req):
   f=controls[i];out=f.with_suffix('.out');tmp=f.with_suffix('.send');tmp.write_text(json.dumps(req));tmp.replace(f);limit=time.monotonic()+12
   while not out.exists() and time.monotonic()<limit:time.sleep(.03)
   self.assertTrue(out.exists());result=json.loads(out.read_text());out.unlink();return result
  def check(i,pred):
   end=time.monotonic()+12
   while time.monotonic()<end:
    val=cmd(i,'get')
    if pred(val):return val
    time.sleep(.04)
   self.fail(str(val))
  for i in range(2):check(i,lambda s:s[3])
  cmd(0,'sync',True);cmd(0,'x',[.1,.28]);time.sleep(.25);cmd(1,'y',[-10,80]);cmd(1,'sync',True)
  v=check(1,lambda s:np.allclose(s[1],[.1,.28]));np.testing.assert_allclose(v[2],[-10,80])
  cmd(1,'x',[.37,.83]);check(0,lambda s:np.allclose(s[1],[.37,.83]))
  cmd(0,'add',str(r[2]));check(0,lambda s:len(s[0])==2)
  for i in range(2):
   procs[i].stdin.write(('SWITCH\t'+new+'\t'+str(r[3+i]).encode().hex()+'\n').encode());procs[i].stdin.flush()
  v=check(0,lambda s:s[0] and s[0][0]==str(r[3]) and s[4]==new and s[3]);self.assertEqual(v[0],[str(r[3]),str(r[2])]);self.assertTrue(v[5])
  check(1,lambda s:s[0]==[str(r[4])] and s[4]==new and s[3]);self.assertTrue((r[0]/'manifest.json').exists())
 def test_all32_visibility_sidecar(self):
  app=W.QApplication.instance() or W.QApplication([]);app.setQuitOnLastWindowClosed(False);p=self.d/'record';data(p,32);path=str(p)
  def start():
   w=ScopeWindow([p]);w.show();until=time.monotonic()+20
   while not w.view_ready and time.monotonic()<until:app.processEvents();QTest.qWait(12)
   self.assertTrue(w.view_ready,w.info.toPlainText());return w
  def close(w):w.close();app.processEvents();w.executor.shutdown(wait=True)
  w=start();self.assertEqual(len(w.visible()),32);self.assertEqual(w.engine.prefetched[path],32)
  items=[w.tree.items[path,'C%02d'%i] for i in range(3)]
  w.tree.clearSelection();items[0].setSelected(True);items[1].setSelected(True);w.tree.click_item(items[1],1)
  self.assertEqual(len(w.visible()),30);w.table.item(2,0).setText('Voltage');w.styles[path,'C02']={'opacity':33};w.table.item(2,2).setText('VG');w.schedule_layout();close(w)
  self.assertTrue((p/'fastscope.layout.json').is_file());w=start();self.assertEqual(len(w.visible()),30);self.assertEqual(w.table.item(2,0).text(),'Voltage');self.assertEqual(w.table.item(2,2).text(),'VG');self.assertEqual(w.styles[path,'C02']['opacity'],33);self.assertFalse(w.sync.isEnabled());close(w)
  # A different recording inheriting model-saved layout must not reset hidden channels.
  stored=json.loads((p/'fastscope.layout.json').read_text());stored['mode']=0
  p=self.d/'next';path=str(p);data(p,32);(p/'layout.enabled').touch()
  (p/'layout.initial.json').write_text(json.dumps(stored))
  w=start();self.assertEqual(len(w.visible()),30);self.assertEqual(w.table.item(2,0).text(),'Voltage');self.assertEqual(w.styles[path,'C02']['opacity'],33);close(w)
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='child':sys.exit(child())
 unittest.main()
