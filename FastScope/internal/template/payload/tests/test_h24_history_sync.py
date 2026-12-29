"""H24: exercise real ScopeWindow processes and the actual selector, not a fake bus."""
import json, multiprocessing as mp, os, struct, sys, tempfile, time, unittest, uuid
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))

def worker(pipe,filename,mode,owner_token):
 from fastscope import gui
 from fastscope.h21_sync import Picker
 from PySide6.QtTest import QTest
 app=gui.W.QApplication([]);p=Path(filename)
 w=gui.ScopeWindow([] if mode=='manual' else [p],owned=mode=='owned',history=mode=='history',token=owner_token,
     owner_title=(p.name,'Model','Model/'+p.name) if mode=='owned' else ('','',''))
 w.show()
 if mode=='manual':w.open_run(p/'manifest.json')
 def work():
  if not pipe.poll():return
  op,*a=pipe.recv()
  try:
   if op=='quit':pipe.send(True);w.close();app.quit();return
   if op=='x':w.manual();w.plots[0].setXRange(*a,padding=0)
   if op=='y':w.plots[0].setYRange(*a,padding=0)
   if op=='switch':w.request_switch(*a)
   if op=='add':w.open_run(*a)
   if op=='picker':
    wanted,accept=a;res={};active=[True]
    def choose():
     d=app.activeModalWidget()
     if not active[0] or not isinstance(d,Picker):return
     for i in range(d.list.count()):
      it=d.list.item(i);label=it.text().split('（')[0].split('  ·  ')[0]
      res[label]=it.checkState()==gui.Qt.CheckState.Checked
      if it.flags()&gui.Qt.ItemFlag.ItemIsEnabled and wanted is not None:
       it.setCheckState(gui.Qt.CheckState.Checked if label in wanted else gui.Qt.CheckState.Unchecked)
     if accept:d.accept()
     else:d.reject()
    gui.QtCore.QTimer.singleShot(50,choose)
    gui.QtCore.QTimer.singleShot(1800,lambda:active[0] and app.activeModalWidget() and app.activeModalWidget().reject())
    QTest.mouseClick(w.sync,gui.Qt.MouseButton.LeftButton);active[0]=False;pipe.send(res);return
   peer=w.peer_controller.p
   pipe.send([bool(w.view_ready and peer and peer.token==w.peer_controller.source()[0]),w.sync.isChecked(),list(w._xlim()),w.plots[0].viewRange()[1] if w.plots else [],
     w.windowTitle(),list(w.paths),w.sync.isEnabled(),peer.token if peer else '',str(w.counts),w.follow.isChecked()])
  except Exception:
   import traceback
   pipe.send({'error':traceback.format_exc()})
 timer=gui.QtCore.QTimer();timer.timeout.connect(work);timer.start(15);app.exec()
def cmd(c,*a):
 c.send(a);assert c.poll(20),a
 v=c.recv();assert not isinstance(v,dict) or 'error' not in v,v
 return v
def until(c,condition):
 deadline=time.monotonic()+15
 while time.monotonic()<deadline:
  val=cmd(c,'state')
  if condition(val):return val
  time.sleep(.06)
 raise AssertionError(val)
def near(xs,a,b):return len(xs)==2 and abs(xs[0]-a)<1e-5 and abs(xs[1]-b)<1e-5

class History(unittest.TestCase):
 def test_real_reopen_picker_live_switch_and_isolation(self):
  with tempfile.TemporaryDirectory() as td:
   old=os.environ.get('TMPDIR');os.environ['TMPDIR']=td
   root=Path(td)/'Project A'/'FastScopeRuns'/'261227_122510';root2=root.with_name(root.name+'_2')
   foreign=Path(td)/'Project B'/'FastScopeRuns'/root.name
   paths=[root/'A',root/'B',root/'C',foreign/'Other',root2/'D',root2/'E'];raw={}
   for j,p in enumerate(paths):
    p.mkdir(parents=True)
    f=p/'group0.bin';raw[f]=b''.join(struct.pack('<dd',k/10,k*(j+1)) for k in range(100));f.write_bytes(raw[f])
    m=p/'manifest.json';raw[m]=json.dumps({'version':1,'run_id':str(uuid.uuid4()),'groups':[{'file':f.name,'names':['v']}]}).encode();m.write_bytes(raw[m]);(p/'layout.enabled').touch()
    if p.name not in ('B','C'):(p/'done').touch()
   token=uuid.uuid4().hex;ps=[];cs=[];ctx=mp.get_context('spawn')
   def start(i,mode):
    a,b=ctx.Pipe();proc=ctx.Process(target=worker,args=(b,str(paths[i]),mode,token if mode=='owned' else None))
    proc.start();b.close();cs.append(a);ps.append(proc);return a
   try:
    A=start(0,'manual');B=start(1,'history');C=start(2,'owned');O=start(3,'history');E=start(5,'history')
    ss=[until(pipe,lambda s:s[0]) for pipe in cs]
    self.assertEqual(ss[0][7],ss[1][7]);self.assertEqual(ss[0][7],ss[2][7]);self.assertNotEqual(ss[0][7],ss[3][7]);self.assertNotEqual(ss[0][7],ss[4][7])
    self.assertTrue(ss[0][4].startswith('A - FastScope'));self.assertTrue(ss[1][4].startswith('B - FastScope'))
    cmd(B,'y',-13,77);cmd(A,'x',1,2)
    self.assertEqual(cmd(A,'picker',None,True),{'A':True,'B':True,'C':True})
    until(C,lambda s:s[1] and near(s[2],1,2))
    b=until(B,lambda s:s[1] and near(s[2],1,2));self.assertTrue(near(b[3],-13,77));frozen=b[8]
    f=paths[1]/'group0.bin';extra=struct.pack('<dd',15,101);raw[f]+=extra
    with f.open('ab') as out:out.write(extra)
    cmd(C,'x',12,14);b=until(B,lambda s:near(s[2],12,14));self.assertEqual(b[8],frozen);self.assertFalse(b[9])
    # Cancel preserves original group, and reselection detaches only the excluded window.
    cmd(A,'picker',['C'],False);self.assertTrue(cmd(B,'state')[1])
    cmd(A,'picker',['B'],True);until(C,lambda s:not s[1])
    # Switch MATLAB-owned C to a different simulation while old history windows remain.
    cmd(C,'switch',str(paths[4]),uuid.uuid4().hex);until(C,lambda s:str(paths[4]) in s[5] and s[7]==ss[4][7])
    self.assertEqual(set(cmd(C,'picker',['E'],True)),{'C','E'})
    cmd(C,'x',4,5);until(E,lambda s:s[1] and near(s[2],4,5));self.assertFalse(near(cmd(B,'state')[2],4,5))
    self.assertEqual(set(cmd(A,'picker',None,False)),{'A','B'})
    # Lease cleanup still excludes closed/crashed historical process.
    ps[1].terminate();ps[1].join(5);self.assertEqual(set(cmd(A,'picker',[],True)),{'A'})
    # Mixed-generation comparison disables sync, even when both project names match.
    cmd(A,'add',str(paths[5]));until(A,lambda s:len(s[5])==2 and not s[6])
    self.assertFalse(cmd(O,'state')[1])
   finally:
    for proc,pipe in zip(ps,cs):
     if proc.is_alive():
      try:cmd(pipe,'quit')
      except Exception:pass
     proc.join(2)
     if proc.is_alive():proc.terminate();proc.join(3)
     pipe.close()
    if old is None:os.environ.pop('TMPDIR',None)
    else:os.environ['TMPDIR']=old
   for f,data in raw.items():self.assertEqual(f.read_bytes(),data)
   for p in (paths[0],paths[1],paths[3],paths[5]):self.assertFalse((p/'layout.current.json').exists())
 def test_legacy_and_custom_roots(self):
  from fastscope.h21_sync import recording_key
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'261227_122510'/'Scope';p.mkdir(parents=True);rid=str(uuid.uuid4())
   self.assertEqual(recording_key(str(p),None),(None,False))
   self.assertFalse(recording_key(str(p),rid)[1]);self.assertNotEqual(recording_key(str(p),rid),recording_key(str(p.with_name('Other')),rid))
   (p/'layout.enabled').touch()
   self.assertTrue(recording_key(str(p),rid)[1])
if __name__=='__main__':unittest.main()
