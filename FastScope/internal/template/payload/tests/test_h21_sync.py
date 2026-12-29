"""Actual open Scope windows in separate processes, with one chooser controlling membership."""
import json, os, sys, tempfile, uuid, struct, time, multiprocessing as mp, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))

def worker(conn,path,token,scope):
 from fastscope import gui
 from fastscope.h21_sync import Picker
 from PySide6.QtTest import QTest
 W,C=gui.W,gui.QtCore
 app=W.QApplication([]);win=gui.ScopeWindow([path],owned=True,token=token,owner_title=(scope,'功率模型','功率模型/'+scope))
 win.show()
 def work():
  if not conn.poll():return
  op,*args=conn.recv()
  try:
   if op=='exit':conn.send(1);win.close();app.quit();return
   if op=='range':win.manual();win.plots[0].setXRange(*args,padding=0)
   if op=='y':win.plots[0].setYRange(*args,padding=0)
   if op=='picker':
    names,accept=args
    out=[]
    def handle():
     dlg=app.activeModalWidget()
     if not isinstance(dlg,Picker):
      return
     for i in range(dlg.list.count()):
      item=dlg.list.item(i);name=item.toolTip().split('/')[-1];out.append(name)
      if item.flags() & gui.Qt.ItemFlag.ItemIsEnabled:
       item.setCheckState(gui.Qt.CheckState.Checked if name in names else gui.Qt.CheckState.Unchecked)
     if accept:dlg.accept()
     else:dlg.reject()
    C.QTimer.singleShot(60,handle);C.QTimer.singleShot(2000,lambda:app.activeModalWidget() and app.activeModalWidget().reject())
    QTest.mouseClick(win.sync,gui.Qt.MouseButton.LeftButton)
    conn.send(out);return
   conn.send((win.windowTitle(),win.sync.isChecked(),list(win._xlim()),win.plots[0].viewRange()[1] if win.plots else [],bool(win.view_ready and win.peer_controller.p)))
  except Exception:
   import traceback
   conn.send({'error':traceback.format_exc()})
 t=C.QTimer();t.timeout.connect(work);t.start(18);app.exec()
def cmd(c,*args):
 c.send(args);assert c.poll(20),args
 v=c.recv();assert not isinstance(v,dict),v
 return v
def until(c,pred):
 t=time.monotonic()+15
 while time.monotonic()<t:
  v=cmd(c,'state')
  if pred(v):return v
  time.sleep(.06)
 raise AssertionError(v)
def pair(x,a,b):return abs(x[0]-a)<1e-5 and abs(x[1]-b)<1e-5
class Sync(unittest.TestCase):
 def test_single_chooser_for_independent_processes(self):
  with tempfile.TemporaryDirectory() as td:
   old=os.environ.get('TMPDIR');os.environ['TMPDIR']=td
   processes=[];cs=[];ctx=mp.get_context('spawn');tk=uuid.uuid4().hex
   try:
    for label in ('Scope A','Scope B','Scope C','other'):
     d=Path(td)/label;d.mkdir();(d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['raw']}]}));(d/'g.bin').write_bytes(b''.join(struct.pack('<dd',k/10,k) for k in range(100)));(d/'done').touch()
     c,q=ctx.Pipe();proc=ctx.Process(target=worker,args=(q,str(d),tk if label!='other' else uuid.uuid4().hex,label));proc.start();q.close();cs.append(c);processes.append(proc)
    a,b,c,other=cs
    for i,pipe in enumerate(cs):
     st=until(pipe,lambda v:v[4]);assert st[0].startswith(('Scope A','Scope B','Scope C','other')[i]+' - FastScope [功率模型]')
    cmd(b,'y',-42,60);cmd(a,'range',1,2)
    assert set(cmd(a,'picker',['Scope B'],True))=={'Scope A','Scope B','Scope C'}
    st=until(b,lambda v:v[1] and pair(v[2],1,2));assert pair(st[3],-42,60);assert not cmd(c,'state')[1]
    cmd(b,'range',3,4);until(a,lambda v:pair(v[2],3,4));assert not cmd(other,'state')[1]
    cmd(a,'picker',['Scope C'],False);assert cmd(b,'state')[1] and not cmd(c,'state')[1]
    cmd(a,'picker',['Scope C'],True);until(b,lambda v:not v[1]);until(c,lambda v:v[1])
    cmd(c,'range',2,3);until(a,lambda v:pair(v[2],2,3));assert pair(cmd(b,'state')[2],3,4)
    # Force crash: stale remote lease must not be offered by the next picker.
    processes[2].terminate();processes[2].join(5)
    assert set(cmd(a,'picker',[],True))=={'Scope A','Scope B'};assert not cmd(a,'state')[1]
   finally:
    for i,p in enumerate(processes):
     if p.is_alive():
      try:cmd(cs[i],'exit')
      except Exception:pass
     p.join(2)
     if p.is_alive():p.terminate();p.join(2)
    if old is None:os.environ.pop('TMPDIR',None)
    else:os.environ['TMPDIR']=old
if __name__=='__main__':unittest.main()
