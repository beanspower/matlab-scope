"""Actual Qt H12 viewport close/reopen under an independent growing raw-file writer."""
import os,sys,time,json,tempfile,struct,threading
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'template/payload/viewer'))
from fastscope import gui
app=gui.W.QApplication.instance() or gui.W.QApplication([])
def wait(fn):
 stop=time.monotonic()+8
 while not fn():
  app.processEvents();time.sleep(.008);assert time.monotonic()<stop
def window(p):
 w=gui.ScopeWindow([str(p)],auto_follow=True);w.show();wait(lambda:w.view_ready and not w.first_frame);return w
def close(w):w.close();app.processEvents()
def mk(p):
 p.mkdir();(p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['iL']}]}))
 (p/'g.bin').write_bytes(b''.join(struct.pack('<2d',i/100.,float(i%2)) for i in range(2000)))
with tempfile.TemporaryDirectory() as tmp:
 r=Path(tmp)/'A';s=Path(tmp)/'B';mk(r);mk(s);stop=threading.Event()
 def write():
  i=2000
  while not stop.wait(.015):
   with (r/'g.bin').open('ab') as f:f.write(struct.pack('<2d',i/100.,i%2));i+=1
 t=threading.Thread(target=write);t.start()
 try:
  w=window(r);w.manual();w.x_unit='ms';w.plots[0].setXRange(4.,6.25,padding=0)
  wait(lambda:tuple(w._xlim())==(4.,6.25));close(w);v=r/'fastscope.view.json';before=json.loads(v.read_text());assert before['x']==[4.,6.25] and not before['follow'] and before['unit']=='ms'
  prev=(r/'g.bin').stat().st_size;wait(lambda:(r/'g.bin').stat().st_size>prev)
  w=window(r);assert tuple(w._xlim())==(4.,6.25) and not w.follow.isChecked() and w.x_unit=='ms'
  w.follow.setChecked(True);wait(lambda:w._xlim()[0]>17);close(w);before=json.loads(v.read_text());assert before['follow']
  w=window(r);wait(lambda:w._xlim()[1]>before['x'][1]);assert w.follow.isChecked() and abs((w._xlim()[1]-w._xlim()[0])-2.25)<1e-6
  w.open_run(str(s));wait(lambda:len(w.paths)==2 and len(w.opening)==0);checkpoint=v.read_bytes()
  w.manual();w.plots[0].setXRange(1.,2.,padding=0);close(w)
  assert v.read_bytes()==checkpoint and not (s/'fastscope.view.json').exists()
  print('PASS real Qt H12 growing capture: fixed [4,6.25]s/ms restored; following retains 2.25s width and advances after reopen; comparison close left both underlying run views untouched.')
 finally:stop.set();t.join()
