"""Exercise the actual legacy menu provider/saved callback with Simulink API mocks."""
from pathlib import Path
import os,shutil,subprocess,tempfile
mat=Path(__file__).resolve().parents[2]/'template/payload/matlab'
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp);shutil.copy(mat/'sl_customization.m',d)
 def fn(name,s):(d/(name+'.m')).write_text(s)
 fn('fastscope_open','function fastscope_open,end');fn('gcbh','function x=gcbh,global active;x=active;end')
 fn('gcs',"function x=gcs,x='Model';end");fn('bdroot',"function x=bdroot(h),x=h;end")
 fn('sl_action_schema',"function s=sl_action_schema,s=struct();end")
 fn('find_system',"function x=find_system(varargin),global sel scans;x=sel;scans=scans+1;end")
 fn('open_system',"function open_system(b,m),global opens;assert(b==2&&strcmp(m,'mask'));opens=opens+1;end")
 fn('cmtest',"""classdef cmtest < handle
properties,f;end
methods,function addCustomMenuFcn(obj,k,f),assert(strcmp(k,'Simulink:ContextMenu'));obj.f=f;end;end
end""")
 fn('get_param',"""function x=get_param(h,k),global token;if ischar(h),h=1;end
switch k
case 'ReferenceBlock',if h==2,x='FastScope/Scope';else,x='';end
case 'MaskType',x='FastScope recording sink';
case 'FunctionName',x='fastscope_capture';
case 'Handle',x=h;
case 'Type',if h==99,x='port';elseif h==88,x='line';else,x='block';end
case 'Object',x=token;
otherwise,error('unexpected field');end;end""")
 fn('qa',"""function qa
global active sel scans opens token;active=2;sel=2;scans=0;opens=0;token=901;
cm=cmtest;sl_customization(cm);ls=feval(cm.f);f=ls{1};q=struct('model',1);
s=feval(f,q);assert(strcmp(s.state,'Enabled'));assert(strcmp(s.label,'FastScope 参数设置…'));
feval(s.callback,q);assert(opens==1);token=902;feval(s.callback,q);assert(opens==1);
for bad={[],3,[2,3],[2,88]},sel=bad{1};r=feval(f,q);assert(strcmp(r.state,'Hidden'));feval(s.callback);assert(opens==1);end
sel=[1,2,99];r=feval(f,q);assert(strcmp(r.state,'Enabled'));
active=3;sel=3;n=scans;r=feval(f);assert(strcmp(r.state,'Hidden')&&scans==n);
active=2;sel=2;q.model=3;r=feval(f,q);assert(strcmp(r.state,'Hidden')&&scans==n);
disp('PASS: real menu schema, single/mixed/stale/cross-model/reused handle; zero layer scans for unrelated block.');
end""")
 subprocess.run([os.environ.get('OCTAVE','octave'),'--no-gui','--quiet','--eval','qa'],cwd=d,check=True)
