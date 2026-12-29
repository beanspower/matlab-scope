"""Actual Octave + Java ProcessBuilder + Python/Qt windows across model generations.
Only the model registry/timer and model save I/O are test doubles, not actual R2016a.
"""
import os,sys,shutil,subprocess,tempfile,struct,json,ast
from pathlib import Path
root=Path(__file__).resolve().parents[2];mat=root/'template/payload/matlab';view=root/'template/payload/viewer'
with tempfile.TemporaryDirectory(prefix='fs-cohort-') as td:
 d=Path(td);m=d/'matlab';v=d/'viewer';m.mkdir();v.mkdir()
 for name in ('fastscope_open','fastscope_last','fastscope_cohort','fastscope_layout'):shutil.copy(mat/(name+'.m'),m)
 for r in ('a','b','新记录','other'):
  p=d/r;p.mkdir();(p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['raw']}]}));(p/'g.bin').write_bytes(b''.join(struct.pack('<dd',i/10,i%4) for i in range(100)));(p/'done').touch()
 # Extract the unchanged minimal timer test double from the owner regression.
 text=(root/'tests/owner_views/owner_regression.py').read_text();lit=text.split("(m/'timer.m').write_text(",1)[1].split('""")',1)[0]+'"""';(m/'timer.m').write_text(ast.literal_eval(lit))
 (m/'bdroot.m').write_text("function r=bdroot(b),if ischar(b),r=b(1);else,r=1+(b==2||b==21);end;end")
 (m/'get_param.m').write_text("""function v=get_param(o,k)
global U Dirty State;
if strcmp(k,'BlockDiagramType'),v='model';return;end
if strcmp(k,'FileName'),v=[num2str(o) '.slx'];return;end
if strcmp(k,'SimulationStatus'),v=State;return;end
if ischar(o),nm={'A','B','A/X','A/Y','B/X'};hs=[1,2,11,12,21];o=hs(strcmp(nm,o));end
switch k
case {'InitFcn','StopFcn'},v='fastscope_cohort(''reset'',gcb);';
case 'Handle',v=o;case 'Object',v=o+100;
case 'UserData',v=U;case 'UserDataPersistent',v='on';
otherwise,error('mock:bad','unexpected property');end
end""")
 (m/'set_param.m').write_text("""function set_param(h,k,v,varargin),global U Dirty;
if strcmp(k,'Dirty'),assert(h==1);Dirty=Dirty+1;else,assert(h==11&&strcmp(k,'UserData'));U=v;end
end""")
 (v/'launch_fastscope.py').write_text("""from fastscope import gui
import sys,os
from pathlib import Path
original=gui.ScopeWindow.show
def show(w):
 original(w)
 if hasattr(w,'qa_timer'):return
 w.qa_timer=gui.QtCore.QTimer(w);w.qa_timer.setInterval(45)
 def tick():
  if not w.view_ready or not w.paths:return
  d=Path(next(iter(w.paths)))
  if w.sync.isEnabled() and not w.sync.isChecked():w.sync.setChecked(True)
  (d/'pid').write_text(str(os.getpid()))
  if (d/'pan').exists():
   (d/'pan').unlink();w.manual();w.plots[0].setXRange(2,4,padding=0)
  lo,hi=w._xlim()
  if abs(lo-2)<1e-7 and abs(hi-4)<1e-7:(d/'at2to4').touch()
 w.qa_timer.timeout.connect(tick);w.qa_timer.start()
gui.ScopeWindow.show=show
raise SystemExit(gui.main(sys.argv[1:]))
""")
 (d/'qa.m').write_text("""function qa
global U Dirty State;U=struct('keep',17);Dirty=0;State='stopped';addpath(fullfile(pwd,'matlab'));
a=fullfile(pwd,'a');b=fullfile(pwd,'b');c=fullfile(pwd,'新记录');other=fullfile(pwd,'other');
fastscope_cohort('reset','A/X');t=fastscope_cohort('start','A/X',a);t2=fastscope_cohort('start','A/Y',b);t3=fastscope_cohort('start','B/X',other);assert(numel(t)==32&&strcmp(t,t2)&&~strcmp(t,t3)&&numel(t3)==32);
fastscope_layout('init','A/X',a);fastscope_last('A/X',a);fastscope_last('A/Y',b);fastscope_last('B/X',other);fastscope_open('A/X');fastscope_open('A/Y');fastscope_open('B/X');wait(a,'pid');wait(b,'pid');wait(other,'pid');pause(.4);
touch(fullfile(a,'pan'));wait(b,'at2to4');assert(exist(fullfile(other,'at2to4'),'file')==0);pid=fileread(fullfile(a,'pid'));
% Real owned timer reads authoritative external JSON and only dirties exact owning model.
layout='{"format":"FastScopeLayout1","records":[{"raw":[false,"Bridge","new alias"]}]}';
id=fopen(fullfile(a,'layout.current.json'),'w');fwrite(id,uint8(layout));fclose(id);ot=getappdata(0,'FastScopeOwnedTimer_H10');
State='running';feval(ot.cb,ot,[]);assert(Dirty==0);State='stopped';clear fastscope_layout;feval(ot.cb,ot,[]);assert(Dirty==1&&U.keep==17&&strcmp(U.FastScopeLayout,layout));feval(ot.cb,ot,[]);assert(Dirty==1);
fastscope_cohort('reset','A/Y');t4=fastscope_cohort('start','A/X',c);assert(~strcmp(t4,t));assert(strcmp(t,fastscope_cohort('get','A/Y',b)));
fastscope_layout('init','A/X',c);assert(strcmp(fileread(fullfile(c,'layout.initial.json')),layout));
fastscope_last('A/X',c);fastscope_open('A/X','refreshOnly');wait(c,'pid');assert(strcmp(pid,fileread(fullfile(c,'pid'))));
disp('PASS two actual Qt peers same generation receive range; B model isolated; stopped-only config/Dirty merge survives clear functions; disjoint next run token and same Qt PID reopens Unicode folder.');
end
function wait(d,s),f=fullfile(d,s);for i=1:600,if exist(f,'file')==2,return;end;pause(.025);end;error('missing %s',f);end
function touch(f),id=fopen(f,'w');fclose(id);end
""")
 env=dict(os.environ,HOME=td,TMPDIR=td,QT_QPA_PLATFORM='offscreen',PYTHONDONTWRITEBYTECODE='1',FASTSCOPE_INTERNAL_SMOKE_DIR='')
 env['PYTHONPATH']=str(view)+os.pathsep+env.get('PYTHONPATH','')
 try:subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=d,env=env,check=True,timeout=55)
 except Exception:
  for p in d.glob('*/viewer.log'):print(p.read_text(errors='replace')[-1800:],file=sys.stderr)
  raise
