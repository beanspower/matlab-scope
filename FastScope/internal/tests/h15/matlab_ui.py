"""Actual Octave evaluation of shipped menu and PREVIEW, and Java pipe;
Simulink selection/wiring/graphics and Python receiver intentionally mocked."""
from pathlib import Path
import ast,json,os,subprocess,sys,shutil,tempfile
root=Path(__file__).resolve().parents[2]; mat=Path(os.environ.get('FASTSCOPE_QA_MAT',root/'template/payload/matlab'))
with tempfile.TemporaryDirectory(prefix='fastscope-h15-') as t:
 d=Path(t);m=d/'matlab';v=d/'viewer';m.mkdir();v.mkdir()
 for f in ('fastscope_open','fastscope_prepare','fastscope_preview','fastscope_topology','fastscope_layout','fastscope_last','fastscope_cohort','sl_customization'):shutil.copy(mat/(f+'.m'),m)
 s=(root/'tests/owner_views/owner_regression.py').read_text();stub=s.split("(m/'timer.m').write_text(",1)[1].split('""")',1)[0]+'"""';(m/'timer.m').write_text(ast.literal_eval(stub))
 def fn(name,s):(m/(name+'.m')).write_text(s)
 fn('bdroot',"function x=bdroot(~),x='A';end");fn('gcs',"function s=gcs,s='A';end")
 fn('gcbh',"function h=gcbh,h=2;end")
 fn('find_system',"function x=find_system(varargin),global sel;x=sel;end")
 fn('open_system',"function open_system(h,mode),global opened;assert(h==2&&strcmp(mode,'mask'));opened=opened+1;end")
 fn('sl_action_schema',"function s=sl_action_schema,s=struct();end")
 fn('cmtest',"""classdef cmtest < handle
 properties,items;end
 methods
 function addCustomMenuFcn(o,tag,f),assert(strcmp(tag,'Simulink:ContextMenu'));o.items=f;end
 end
 end""")
 fn('get_param',"""function x=get_param(h,k),global lab dirty sel ud gl gate extra manual testmode simstatus compiled portlabel;
if ischar(h),if strcmp(h,'A'),h=1;else,h=2;end;end
switch k
case 'Handle',x=h;case 'Object',x=h+100;case 'FileName',x='A.slx';case 'SimulationStatus',x=simstatus;case 'Dirty',x=dirty;case 'BlockDiagramType',x='model';
case 'UserData',x=ud;case 'UserDataPersistent',x='on';
case 'fsNames',x=manual;
case 'InputSignalNames',if h==42&&testmode==1,x={'<legH>','legL'};elseif h==42&&compiled,x={'compiledA','compiledB'};else,x={};end
case 'CompiledPortWidths',if h==42&&compiled,x=struct('Inport',[2,1]);else,x=struct();end
case 'PortConnectivity',if h==2&&testmode==1,x=struct('SrcBlock',{42,43,-1},'SrcPort',{0,0,-1});else,x=[];end
case 'fsPorts',x='3';case 'Type',x='block';case 'ReferenceBlock',if h==2,x='FastScope/Scope';else,x='other/Scope';end
case 'MaskType',x='FastScope recording sink';case 'FunctionName',x='fastscope_capture';
case 'PortHandles',if h==2,x=struct('Inport',[10,11,12]);elseif h==42,x=struct('Inport',[20,21],'Outport',22);elseif h==44&&testmode==3,x=struct('Inport',[51,52],'Outport',25);else,x=struct('Outport',25);end
case 'Line',switch h,case 10,x=30;case 11,x=31;case 12,x=extra;case 20,x=32;case 21,x=gl;case 51,x=71;case 52,x=72;otherwise,x=-1;end
case 'LineParent',if h==32,x=34;else,x=-1;end
case 'SrcBlockHandle',switch h,case 30,if testmode==1,x=-1;else,x=42;end;case 71,x=81;case 72,x=82;case 31,x=43;case 36,x=46;case 33,x=44;case 34,x=45;otherwise,x=-1;end
case 'SrcPortHandle',if h==37||(h==30&&testmode==1),x=-1;else,x=25;end
case 'BlockType',if h==42||(h==44&&testmode==3),x='Mux';elseif h==43&&testmode==5,x='From';else,x='Gain';end
case 'GotoTag',if h==43&&testmode==5,x='Vctrl';else,x='';end
case 'Name',switch h,case 34,x=lab;case 30,if testmode==2,x='bundle';else,x='';end;case 33,if testmode==1||testmode==2,x='';else,x='gl';end;case 71,x='sub1';case 72,x='sub2';case 36,x='sense';case 43,x='trendsamp';case 25,x=portlabel;otherwise,x='';end
case 'SignalNameFromLabel',if h==31,x=gate;else,x='';end
otherwise,error('mock:notSupported','no property');end;end""")
 fn('set_param',"""function set_param(o,k,x,varargin),global dirty ud;if strcmp(k,'Dirty'),dirty=x;else,assert(o==2&&strcmp(k,'UserData'));ud=x;end;end""")
 (v/'launch_fastscope.py').write_text("""import sys,json
from pathlib import Path
bridge=Path(sys.argv[sys.argv.index('--preview-layout-dir')+1]);Path('bridge').write_text(str(bridge))
for b in sys.stdin.buffer:
 with open('pipe.log','ab') as f:f.write(b)
 if b.startswith(b'PREVIEW\\t'):
  obj=json.loads(bytes.fromhex(b[8:].decode()));p=Path('received');p.write_text(json.dumps(obj,ensure_ascii=False))
  if obj['ports'][0][0]=='exit_now':
   (bridge/'layout.current.json').write_text('{"format":"FastScopeLayout1","pending_channels":[["gh",false]]}');break
""")
 (d/'qa.m').write_text("""function qa
addpath(fullfile(pwd,'matlab'));global lab dirty sel opened ud;ud=struct('unrelated',17);lab='gh';dirty='off';sel=2;opened=0;
global gl gate extra manual testmode simstatus compiled portlabel;simstatus='stopped';compiled=false;portlabel='';manual='';testmode=0;gl=33;gate='<gate>';extra=-1;
cm=cmtest;sl_customization(cm);q=struct('model',1);items=feval(cm.items);assert(numel(items)==1&&isequal(items,feval(cm.items,q)));
f=items{1};a=feval(f);assert(strcmp(a.state,'Enabled'));a=feval(f,q);assert(strcmp(a.tag,'FastScope:Parameters'));feval(a.callback);assert(opened==1);
for z={[],[2,3],3},sel=z{1};assert(strcmp(feval(f,q).state,'Hidden'));feval(a.callback,q);assert(opened==1);end
sel=2;q.model=3;assert(strcmp(feval(f,q).state,'Hidden'));q.model=1;
assert(strcmp(fastscope_preview(2,3),'{"ports":[["gh","gl"],["gate"],[]]}'));fastscope_open('A/Scope');waitfor('gh');
% H17: first-open aliases take priority over physical Mux line names, even
% before the first capture; renaming the same slots refreshes the same child.
manual='高侧,低侧;门控;notWired';fastscope_open('A/Scope');waitfor('高侧');
assert(strcmp(fastscope_preview(2,3),'{"ports":[["高侧","低侧"],["门控"],[]]}'));
manual=['<A' char(9) 'B>,quoted"alias;;'];raw=fastscope_preview(2,3);assert(~isempty(strfind(raw,'<A B>'))&&isempty(strfind(raw,char(9))));
manual='GH_NEW,;GATE_NEW;';fastscope_open('A/Scope');waitfor('GH_NEW');
assert(strcmp(fastscope_preview(2,3),'{"ports":[["GH_NEW","gl"],["GATE_NEW"],[]]}'));
manual=';v1,,v3;';out=fastscope_preview(2,3);assert(~isempty(strfind(out,'"v1","未命名信号 (P2)","v3"')));
% No source on the incoming line segment: fall back to known PortConnectivity
% and receiver Mux InputSignalNames. Test parent-only label vs unnamed children.
manual='';lab='';testmode=1;assert(strcmp(fastscope_preview(2,3),'{"ports":[["legH","legL"],["gate"],[]]}'));
testmode=2;assert(strcmp(fastscope_preview(2,3),'{"ports":[["bundle"],["gate"],[]]}'));
testmode=3;lab='gh';assert(strcmp(fastscope_preview(2,3),'{"ports":[["gh","sub1","sub2"],["gate"],[]]}'));
% Production prepare with true compiled widths: partial manual names retain
% automatic fallback at exactly the same slot; historical field/raw layout intact.
testmode=1;lab='';manual='Configured,;ManualGate;';
assert(strcmp(fastscope_preview(2,3),'{"ports":[["Configured","legL"],["ManualGate"],[]]}'));
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',fullfile(pwd,'isolated'));files=fastscope_prepare('A/Scope',[2 1 1],manual,false);
txt=fileread(fullfile(fileparts(files{1}),'manifest.json'));assert(~isempty(strfind(txt,'"names":["Configured","legL"]'))&&~isempty(strfind(txt,'"displayNames":["Configured","legL"]')));
% Wrong nonzero declared count must still fail validation at actual capture.
try fastscope_prepare('A/Scope',[3 1 1],manual,false);error('missing validation');catch err,assert(strcmp(err.identifier,'FastScope:Names'));end
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR','');clear fastscope_last;manual='';testmode=0;lab='gh';
gl=-1;extra=36;raw=fastscope_preview(2,3);assert(strcmp(raw,'{"ports":[["gh"],["gate"],["sense"]]}'));
gate='';raw=fastscope_preview(2,3);assert(isempty(strfind(raw,'trendsamp'))&&~isempty(strfind(raw,'未命名信号 (P2)')));
extra=37;raw=fastscope_preview(2,3);assert(~isempty(strfind(raw,',[]]')));gl=33;extra=-1;gate='gate';
% Rewiring while dirty -> first owner tick. Double-click refreshes immediately.
lab='renamed';dirty='on';tm=getappdata(0,'FastScopeOwnedTimer_H10');feval(tm.cb,tm,[]);waitfor(lab);
lab='再次';fastscope_open('A/Scope');waitfor(lab);assert(isempty(fastscope_last('A/Scope')));
lab='exit_now';fastscope_open('A/Scope');waitfor(lab);pause(.2);old=fileread('bridge');assert(exist(fullfile(old,'manifest.json'),'file')==0);
feval(tm.cb,tm,[]);assert(ud.unrelated==17&&~isempty(strfind(ud.FastScopeLayout,'pending_channels')));
lab='reopened';fastscope_open('A/Scope');waitfor(lab);new=fileread('bridge');assert(~strcmp(new,old)&&strcmp(fileread(fullfile(new,'layout.initial.json')),ud.FastScopeLayout));
mkdir('first-run');fastscope_layout('init',2,'first-run');assert(strcmp(fileread('first-run/layout.initial.json'),ud.FastScopeLayout));
% H19: fresh compiled Mux width and names resolved independently from static
% labels; terminal PREVIEW must attest unchanged source, not match strings.
lab='';gate='';simstatus='running';compiled=true;manual='';
files=fastscope_prepare('A/Scope',[3 1 1],manual,false,[0 2 0]);folder=fileparts(files{1});
manifest=fileread(fullfile(folder,'manifest.json'));
assert(~isempty(strfind(manifest,'"displayNames":["compiledA[1]","compiledA[2]","gl"]')));
assert(~isempty(strfind(manifest,'"dtype":"boolean"')));
waitpipe('SWITCH');compiled=false;simstatus='stopped';
fastscope_open('A/Scope');waitfor('"unchanged": [true, true, false]');
stopped=fileread('received');assert(~isempty(strfind(stopped,'未命名信号')));
% Same number of ports, changed explicit label/reconnect → do not attest.
lab='newwire';fastscope_open('A/Scope');waitfor('"unchanged": [false, true, false]');
gl=-1;fastscope_open('A/Scope');assert(~isempty(strfind(fastscope_preview(2,3),'newwire')));
% Replay exact owner/record provenance not possible for another run folder.
[~,~,~,ids]=fastscope_preview(2,3);assert(isempty(fastscope_topology('hint',2,'other-record',ids)));
% H20 reproduction: source output port bears the real name while graphical
% line, propagated label and input labels are empty. Live-owned manifest
% previously showed an unnamed placeholder but history used original name.
gl=33;gate='';lab='';manual='';testmode=0;portlabel='VDS';compiled=false;simstatus='running';
files=fastscope_prepare('A/Scope',[2 1 1],manual,true);folder=fileparts(files{1});
mf=fileread(fullfile(folder,'manifest.json'));
assert(~isempty(strfind(mf,'"names":["VDS","gl"]')),'History must keep true port names');
assert(~isempty(strfind(mf,'"displayNames":["VDS","gl"]')),'Live names must match proven historical labels');
assert(~isempty(strfind(mf,'"displayNames":["VDS"]')),'Direct port name absent');
compiled=false;simstatus='stopped';fastscope_open('A/Scope');waitfor('"unchanged": [true, true, false]');
portlabel='VDS_NEW';fastscope_open('A/Scope');waitfor('"unchanged": [false, false, false]');
% Genuine name from a From tag is explicit routing metadata, not the
% block's arbitrary display Name. Existing generic output ports stay unnamed.
portlabel='Out1';testmode=5;simstatus='running';files=fastscope_prepare('A/Scope',[2 1 1],'',true);
mf=fileread(fullfile(fileparts(files{1}),'manifest.json'));
assert(~isempty(strfind(mf,'"names":["Vctrl"]'))&&~isempty(strfind(mf,'"displayNames":["Vctrl"]')));
testmode=0;files=fastscope_prepare('A/Scope',[2 1 1],'',true);
mf=fileread(fullfile(fileparts(files{1}),'manifest.json'));
assert(~isempty(strfind(mf,'"names":["trendsamp"]')),'Legacy archivable source descriptions unchanged');
assert(isempty(strfind(mf,'"displayNames":["trendsamp"]')),'Generic source block is not a signal name');
% Mixed user alias and blank slot: auto resolution of actual signal survives.
portlabel='VDS';manual='Manual,;ManualV;';files=fastscope_prepare('A/Scope',[2 1 1],manual,true);
mf=fileread(fullfile(fileparts(files{1}),'manifest.json'));
assert(~isempty(strfind(mf,'"displayNames":["Manual","gl"]')));
% Actual MATLAB metadata emitter: original physical widths, paired Re/Im
% names, preserved shape and explicit wide-bit approximation metadata.
manual='M1,M2,M3,M4;Z1,Z2;wide';extra=36;files=fastscope_prepare('A/Scope',[4 2 1],manual,true,[0 0 4],[0 1 0],{[2 2],[1 2],1});
folder=fileparts(files{1});mf=fileread(fullfile(folder,'manifest.json'));
assert(~isempty(strfind(mf,'"names":["Z1.Re","Z1.Im","Z2.Re","Z2.Im"]')));
assert(~isempty(strfind(mf,'"displayNames":["Z1.Re","Z1.Im","Z2.Re","Z2.Im"]')));
assert(~isempty(strfind(mf,'"shape":[2,2]'))&&~isempty(strfind(mf,'"complex":true'))&&~isempty(strfind(mf,'"precision":"binary64-rounded"')));
out=getenv('FASTSCOPE_H20_FIXTURE');
if ~isempty(out),mkdir(out);copyfile(fullfile(folder,'manifest.json'),out);end
end
function waitpipe(s),for i=1:200,if exist('pipe.log','file')&&~isempty(strfind(fileread('pipe.log'),s)),return;end;pause(.025);end;error('missing pipe %s',s);end
function waitfor(s),for i=1:200,if exist('received','file')&&~isempty(strfind(fileread('received'),s)),return;end;pause(.025);end;error('missing %s',s);end
""")
 env=dict(os.environ,HOME=t,TMPDIR=t);subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','--no-history','-qf','--eval','qa'],env=env,cwd=d,timeout=40,check=True)
 print('PASS: single-model selection, no stale or multiple targets, explicit mask open, arity zero/one on factory/schema/action, Mux labels/propagation without source-block aliases, real add/delete/rename/dangling/same count, actual Java PREVIEW startup/dirty/reopen path and Unicode; H17 configured aliases, nested Mux/InputSignalNames/PortConnectivity fallback, merged gaps, unknown width declaration, captured names and width validation.')
