"""Two isolated, real Qt scope processes sharing only the production X-range bus.
Linux QT_QPA_PLATFORM=offscreen; never uses MATLAB, projects or user data."""
import os,sys,struct,json,tempfile,time,uuid,traceback
import multiprocessing as mp
from pathlib import Path

def child(p,path,token):
 from fastscope import gui
 from PySide6.QtTest import QTest
 app=gui.W.QApplication([]);w=gui.ScopeWindow([path],owned=True,token=token);w.resize(960,900);w.show();w.activateWindow()
 def service():
  if not p.poll():return
  try:
   cmd,*args=p.recv()
   if cmd=='sync':w.sync.setChecked(True)
   elif cmd=='split':w.mode.setCurrentIndex(1)
   elif cmd=='x':w.manual();w.plots[0].setXRange(*args,padding=0)
   elif cmd=='y':
    for plot in w.plots:plot.setYRange(*args,padding=0)
   elif cmd=='refresh':w.refresh_once()
   elif cmd=='key':w.graphics.setFocus();QTest.keyClick(w.graphics.viewport(),getattr(gui.Qt.Key,'Key_'+args[0]))
   elif cmd=='exit':p.send(None);w.close();app.quit();return
   elif cmd!='state':raise AssertionError(cmd)
   state={'p':os.getpid(),'ready':w.view_ready,'x':w._xlim(),'y':{},'curves':{},'point':{},'stage':w.stage,'cap':w.counts.get(path)}
   for k,c in w.curves.items():
    x,y=c.getData();x=[] if x is None else x.tolist();y=[] if y is None else y.tolist()
    state['curves'][k[1]]=[x,y];state['y'][k[1]]=w.plots_by_key[k].viewRange()[1]
    marker=w.markers.get(k)
    state['point'][k[1]]=bool(c.opts.get('symbol') is not None and x) or bool(marker is not None and len(marker.points()))
   p.send(state)
  except Exception:p.send({'error':traceback.format_exc()})
 timer=gui.QtCore.QTimer();timer.timeout.connect(service);timer.start(12);app.exec()
def call(p,*op):
 p.send(op);assert p.poll(8),op
 res=p.recv()
 if isinstance(res,dict) and 'error' in res:raise AssertionError(res['error'])
 return res
def wait(p,predicate,desc):
 deadline=time.monotonic()+14
 while time.monotonic()<deadline:
  st=call(p,'state')
  if predicate(st):return st
  time.sleep(.045)
 raise AssertionError((desc,st))
def near(a,b):return len(a)==len(b) and all(abs(x-y)<1e-5 for x,y in zip(a,b))
def on_range(st,x):return near(st['x'],x)
def curve(st,k,x,y):
 xx,yy=st['curves'].get(k,[[],[]]);return near(xx,x) and near(yy,y)
def segment(st,k,a,b,va,vb):
 xx,yy=st['curves'].get(k,[[],[]]);return len(xx)>=2 and abs(xx[0]-a)<1e-6 and abs(xx[-1]-b)<1e-6 and abs(yy[0]-va)<1e-6 and abs(yy[-1]-vb)<1e-6
def append(path,name,rows):
 with (path/(name+'.bin')).open('ab') as f:
  for t,v in rows:f.write(struct.pack('<dd',t,v))
def run(path,groups):
 path.mkdir();spec=[]
 for name,rows,kind in groups:
  append(path,name,rows);spec.append(dict(names=[name],file=name+'.bin',interpolation=kind,connected=True))
 (path/'manifest.json').write_text(json.dumps(dict(version=1,groups=spec)))
def main():
 root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'template/payload/viewer'))
 os.environ['QT_QPA_PLATFORM']='offscreen';ctx=mp.get_context('spawn');procs=[];channels=[]
 with tempfile.TemporaryDirectory() as d:
  t=Path(d);a=t/'A';b=t/'B';run(a,[('drive',[(i*.25,i%7) for i in range(101)],'linear')]);run(b,[('V',[(0,0),(10,100)],'linear'),('gate',[(0,1),(10,0)],'hold'),('single',[(5,7)],'linear')])
  token=uuid.uuid4().hex
  try:
   for path in [a,b]:
    p,q=ctx.Pipe();proc=ctx.Process(target=child,args=(q,str(path),token));proc.start();procs.append(proc);channels.append(p);q.close()
   pa,pb=channels
   for p in channels:wait(p,lambda s:s['ready'] and bool(s['curves']),'initial ready')
   call(pb,'split');wait(pb,lambda s:len(s['curves'])==3,'3 traces')
   call(pa,'sync');time.sleep(.25);call(pb,'sync');time.sleep(.4)
   call(pa,'y',-50,50);call(pb,'y',-100,100)
   call(pa,'x',4,6);s=wait(pb,lambda s:on_range(s,[4,6]) and segment(s,'V',4,6,40,60) and segment(s,'gate',4,6,1,1),'sparse linear/ZOH')
   assert near(s['y']['V'],[-100,100]),s
   assert curve(s,'single',[5],[7]) and s['point']['single'],s
   call(pb,'key','V');s=wait(pb,lambda s:39-1e-5<=s['y']['V'][0]<40 and 60<s['y']['V'][1]<=61+1e-5,'V fitted clipped analog range')
   assert s['y']['gate'][0]<1<s['y']['gate'][1] and near(s['x'],[4,6]),s
   assert near(call(pa,'state')['y']['drive'],[-50,50])
   append(b,'V',[(20,200)]);append(b,'gate',[(20,1)])
   call(pa,'x',14,16);s=wait(pb,lambda s:on_range(s,[14,16]) and not any(v[0] for v in s['curves'].values()) and '超出当前快照' in s['stage'],'no extrapolation')
   assert '刷新快照一次' in s['stage'] and list(s['cap'])==[2,2,1],s
   call(pb,'refresh');s=wait(pb,lambda s:on_range(s,[14,16]) and segment(s,'V',14,16,140,160) and segment(s,'gate',14,16,0,0),'refresh snapshot')
   assert '超出当前快照' not in s['stage'] and list(s['cap'])==[3,3,1],s
   call(pb,'key','F');wait(pb,lambda s:on_range(s,[0,20]) and s['y']['V'][0]<=0 and s['y']['V'][1]>=200,'F full B snapshot X/Y')
   wait(pa,lambda s:on_range(s,[0,20]),'sync F X');assert near(call(pa,'state')['y']['drive'],[-50,50])
   for x in [3,9,17,5,8,11,1,14,8]:call(pa,'x',x,x+.25);time.sleep(.03)
   pred=lambda s:on_range(s,[8,8.25]) and segment(s,'V',8,8.25,80,82.5)
   s=wait(pb,pred,'rapid sync latest');time.sleep(.5);assert pred(call(pb,'state'))
   print('PASS: real independent Qt scope PIDs',call(pa,'state')['p'],s['p'],'linear 40..60/ZOH=1, single marker, V clipped Y, F full, stable independent Y, frozen outside no trace, explicit refresh recovers 140..160, rapid final 80..82.5')
  finally:
   for p,proc in zip(channels,procs):
    try:call(p,'exit')
    except Exception:pass
    proc.join(4)
    if proc.is_alive():proc.terminate();proc.join(2)
if __name__=='__main__':main()
