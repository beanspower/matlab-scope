"""Shipped MATLAB launcher + real Java child-process pipes + test doubles for timer and Simulink.
Run with GNU Octave Java enabled; no MATLAB, Windows or Simulink claim.
"""
import os,sys,shutil,subprocess,tempfile,time
from pathlib import Path
src=Path(__file__).resolve().parents[2]/'template/payload/matlab'
with tempfile.TemporaryDirectory(prefix='fastscope-owner-') as tmp:
    d=Path(tmp);m=d/'matlab';v=d/'viewer';m.mkdir();v.mkdir()
    for name in ('fastscope_open.m','fastscope_last.m','fastscope_cohort.m'):shutil.copy(src/name,m/name)
    for r in ('a','b','运行 C'):
        p=d/r;p.mkdir();(p/'manifest.json').write_text('{}');(p/'group0.bin').write_bytes(b'unchanged')
    (v/'launch_fastscope.py').write_text("""import sys,os,time,threading
from pathlib import Path
p=Path(sys.argv[1]);mode='owned' if '--owner-stdin' in sys.argv else 'manual';pid=os.getpid()
def event(s): (p/(mode+'_'+str(pid)+'_'+s)).touch()
event('open')
def pipe():
    for line in sys.stdin:
        if line.strip()=='SHOW':event('show')
        elif line.startswith('SWITCH'):
            _,cohort,hexpath=line.strip().split(chr(9));target=Path(bytes.fromhex(hexpath).decode());(target/('switched_'+str(pid))).touch()
    event('eof')
    os._exit(0)
if mode=='owned':threading.Thread(target=pipe,daemon=True).start()
for i in range(2000):
    if (p/('quit_'+str(pid))).exists():break
    time.sleep(.01)
""")
    (m/'bdroot.m').write_text("function r=bdroot(b),r=b(1);end")
    (m/'get_param.m').write_text("""function v=get_param(o,k)
global generations
if ischar(o)
 n=double(o(1)) - double('A')+1;
 if strcmp(k,'FileName'),v=[o(1) '.slx'];return;end
 if strcmp(k,'BlockDiagramType'),v='model';return;end
 if strcmp(k,'Handle'),if numel(o)==1,v=n;else,v=n+10;end;return;end
else
 n=mod(o-1,10)+1;if generations(n)<1,error('mock:closed','closed');end
 if strcmp(k,'Object'),v=100*generations(n)+o;return;end
end
error('mock:param','unexpected');
end
""")
    (m/'timer.m').write_text("""classdef timer < handle
properties
cb
Running='off'
end
methods
function obj=timer(varargin),k=find(strcmp(varargin(1:2:end),'TimerFcn'));obj.cb=varargin{2*k};end
function yes=isvalid(~),yes=true;end
function start(obj),obj.Running='on';end
function stop(obj),obj.Running='off';end
function result=get(obj,k),result=obj.(k);end
function yes=isequal(a,b),yes=strcmp(a.Running,b.Running);end
end
end
""")
    (d/'qa.m').write_text("""function qa
global generations;generations=[1,1];addpath(fullfile(pwd,'matlab'));a=fullfile(pwd,'a');b=fullfile(pwd,'b');c=fullfile(pwd,'运行 C');
fastscope_last('A/Scope',a);fastscope_last('B/Scope',b);fastscope_open('A/Scope','refreshOnly');assert(isempty(dir(fullfile(a,'owned_*_open'))));
fastscope_open('A/Scope');fastscope_open('B/Scope');fastscope_open(a);ev(a,'owned_*_open',1);ev(a,'manual_*_open',1);ev(b,'owned_*_open',1);
t=getappdata(0,'FastScopeOwnedTimer_H10');clear fastscope_open;
fastscope_open('A/Scope');ev(a,'owned_*_show',1);ev(a,'owned_*_open',1);
% Close A's GUI, leaving model open; same run can immediately be relaunched.
j=dir(fullfile(a,'owned_*_open'));pid=regexp(j.name,'[0-9]+','match','once');touch(fullfile(a,['quit_' pid]));pause(.25);
fastscope_open('A/Scope');ev(a,'owned_*_open',2);
% Same A child should switch to a distinct new recording, keeping B separate.
fastscope_last('A/Scope',c);fastscope_open('A/Scope','refreshOnly');ev(c,'switched_*',1);assert(isempty(dir(fullfile(c,'owned_*_open'))));
% Reopened same-name model, recycled numeric handle but different object:
generations(1)=2;feval(t.cb,t,[]);ev(a,'owned_*_eof',1);assert(isempty(dir(fullfile(c,'owned_*_eof'))));
assert(isempty(dir(fullfile(b,'owned_*_eof'))));assert(isempty(dir(fullfile(a,'manual_*_eof'))));
fastscope_open('B/Scope');ev(b,'owned_*_show',1);
% Leave B and manual child alive at exit to test real OS pipe closure.
end
function touch(f),id=fopen(f,'w');fclose(id);end
function ev(folder,pattern,n)
for k=1:100,if numel(dir(fullfile(folder,pattern)))==n,return;end;pause(.03);end
error('qa:timeout','%s %s want %d',folder,pattern,n);
end
""")
    env=dict(os.environ,HOME=tmp,FASTSCOPE_INTERNAL_SMOKE_DIR='')
    subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=d,check=True,env=env,timeout=45)
    for _ in range(150):
        if list((d/'b').glob('owned_*_eof')):break
        time.sleep(.02)
    assert list((d/'b').glob('owned_*_eof')), 'owner process exit did not send EOF'
    manual=int(next((d/'a').glob('manual_*_open')).name.split('_')[1]);os.kill(manual,0);(d/'a'/f'quit_{manual}').touch()
    for r in ('a','b','运行 C'):assert (d/r/'group0.bin').read_bytes()==b'unchanged'
    print('PASS: real Java pipes; reopen SHOW no duplicate, reopen after GUI close, two independent runs, model identity/name reuse, second model unaffected, parent exit EOF, detached manual viewer survives, samples untouched.')
