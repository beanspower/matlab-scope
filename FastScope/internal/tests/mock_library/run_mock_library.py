from pathlib import Path
import tempfile,os,shutil
import subprocess, sys

# Simulation only: executes the shipped generator with isolated MATLAB API doubles.
# Requires Python 3 + GNU Octave; never writes a model or requires Simulink.
repo=Path(__file__).resolve().parents[2]
src=repo/'template/payload/matlab/fastscope_build_library.m'
tmp=tempfile.TemporaryDirectory(prefix='fs-hf3-builder-')
d=Path(tmp.name)
(d/'new').mkdir();shutil.copyfile(src,d/'new/fastscope_build_library.m')
s=src.read_text(encoding='utf8')
neutral=s.index("add_block('built-in/S-Function'")
mask=s.index('m=Simulink.Mask',neutral)
(d/'old').mkdir()
(d/'old/fastscope_build_library.m').write_text(s[:neutral]+
    "add_block('built-in/S-Function',block,'FunctionName','fastscope_capture','Position',[70 65 190 135]);\n"+s[mask:])
(d/'literal').mkdir()
s=(d/'new/fastscope_build_library.m').read_text()
a=s.index("add_block('built-in/S-Function'"); b=s.index('m=Simulink.Mask',a)
(d/'literal/fastscope_build_library.m').write_text(s[:a]+"add_block('built-in/S-Function',block,'Parameters','1,'''',''on''','FunctionName','fastscope_capture','Position',[70 65 190 135]);\n"+s[b:])
def put(n,text):
 p=d/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
put('bdIsLoaded.m',"function y=bdIsLoaded(lib)\nglobal Q;y=Q.open;\nend\n")
put('new_system.m',"function new_system(lib,type)\nglobal Q;assert(strcmp(lib,'FastScope')&&strcmp(type,'Library'));assert(~Q.open); Q.open=true;\nend\n")
put('close_system.m',"function close_system(lib,save)\nglobal Q;assert(Q.open&&save==0);Q.open=false;Q.closed=true;\nend\n")
put('get_param.m',"""function v=get_param(obj,key)
global Q; assert(strcmp(obj,'FastScope'));
switch key
case 'ObjectParameters', v=struct('EnableLBRepository',1);
otherwise,error('Unexpected get_param %s',key);
end
end
""")
put('add_block.m',"""function add_block(source,block,varargin)
global Q;assert(strcmp(source,'built-in/S-Function')&&strcmp(block,'FastScope/Scope')&&Q.open);
Q.fn='system';Q.parameters='';Q.added=true;
if Q.eagername
  loc=find(strcmp(varargin(1:2:end),'FunctionName'));
  if ~isempty(loc)
    i=2*loc-1; fsqa_arg(varargin{i:i+1});varargin(i:i+1)=[];
  end
end
for i=1:2:numel(varargin),fsqa_arg(varargin{i:i+1});end
end
""")
put('fsqa_arg.m',"""function fsqa_arg(name,val)
global Q;
switch name
case 'Position',assert(isequal(val,[70 65 190 135]));
case 'Parameters',Q.parameters=val;
case 'FunctionName'
 assert(strcmp(val,'fastscope_capture'));
 args=eval(['{' Q.parameters '}']);
 if numel(args)~=3,error('MockSfun:ParamCount','S-function defined 3 parameters, dialog has %d',numel(args));end
 assert(isequal(args{1},1)&&ischar(args{2})&&isempty(args{2}));
 assert(isequal(args{3},0)||isequal(args{3},'on'));
 Q.bootstrap=args;Q.fn=val;
otherwise,error('Unexpected condition');
end
end
""")
put('set_param.m',"""function set_param(obj,varargin)
global Q;
if strcmp(obj,'FastScope')
 for i=1:2:numel(varargin)
  switch varargin{i}
  case 'Lock',Q.lock=varargin{i+1};
  case 'EnableLBRepository',Q.browser=varargin{i+1};
  otherwise,error('Unexpected library parameter');
  end
 end
else
 assert(strcmp(obj,'FastScope/Scope')&&Q.added);
 for i=1:2:numel(varargin)
    k=varargin{i};v=varargin{i+1};
    if strcmp(k,'Parameters')&&strcmp(v,'fsPorts,fsNames,fsLive')
        assert(isequal(Q.fields,{'fsPorts','fsNames','fsLive'}));
        assert(isequal(Q.values,{'1','','on'}));
        assert(isequal(Q.evals,{'on','off','off'}));
        assert(isequal(Q.types,{'edit','edit','checkbox'}));
        assert(isequal(Q.tune,{'off','off','off'}));
        assert(strcmp(Q.fn,'fastscope_capture'));Q.parameters=v;Q.symbolic=true;
    elseif strcmp(k,'MaskSelfModifiable'),assert(strcmp(v,'on'));
    elseif strcmp(k,'MaskInitialization'),assert(strcmp(v,'fastscope_open(gcb,''configOnly'',fsPorts);'));
    elseif strcmp(k,'OpenFcn'),assert(strcmp(v,'fastscope_open(gcb);'));
    elseif strcmp(k,'MaskIconUnits'),assert(strcmp(v,'normalized'));
    elseif strcmp(k,'MaskDisplay'),assert(numel(strfind(v,'plot('))==3&&~isempty(strfind(v,'color(''blue'')')));
    elseif any(strcmp(k,{'InitFcn','StopFcn'})),assert(strcmp(v,'fastscope_cohort(''reset'',gcb);'));
    elseif strcmp(k,'PreSaveFcn'),assert(strcmp(v,'fastscope_layout(''save'',gcb);'));Q.cb=true;
    else,fsqa_arg(k,v);end
 end
end
end
""")
put('+Simulink/Mask.m',"""classdef Mask < handle
properties
Type
Description
end
methods(Static)
function m=create(block)
global Q;assert(strcmp(Q.fn,'fastscope_capture')&&numel(Q.bootstrap)==3);
Q.mask=true;m=Simulink.Mask();
end
end
methods
function addParameter(m,varargin)
global Q;v=struct(varargin{:});assert(Q.mask);Q.fields{end+1}=v.Name;Q.values{end+1}=v.Value;Q.types{end+1}=v.Type;Q.evals{end+1}=v.Evaluate;Q.tune{end+1}=v.Tunable;
end
function b=addDialogControl(m,type,id)
global Q;assert(strcmp(type,'pushbutton')&&strcmp(id,'fsReopen'));b=MockButton();Q.button=b;
end
end
end
""")
put('MockButton.m',"""classdef MockButton < handle
properties
Prompt
Callback
end
end
""")
put('save_system.m',"""function save_system(lib,dest)
global Q;assert(strcmp(lib,'FastScope')&&Q.symbolic&&strcmp(Q.lock,'on')&&strcmp(Q.browser,'on'));
assert(Q.cb);assert(strcmp(Q.button.Callback,'fastscope_open(gcb);'));assert(strcmp(Q.button.Prompt,'Open current / last recording'));
assert(strcmp(dest,fullfile(fileparts(which('fastscope_build_library')),'FastScope.slx')));
Q.saved=true;
end
""")
put('runone.m',"""function runone(whichcase,eager,pass)
global Q;Q=struct('open',false,'added',false,'symbolic',false,'closed',false,'saved',false,'eagername',eager);
Q.fields={};Q.values={};Q.types={};Q.evals={};Q.tune={};Q.fn='';
where=fullfile(pwd,whichcase);addpath(where,'-begin');clear fastscope_build_library;
failed=false;
try fastscope_build_library;
catch e
 if ~strcmp(e.identifier,'MockSfun:ParamCount'),rethrow(e);end
 failed=true;fprintf('%s: %s\n',whichcase,e.message);
end
assert(failed~=pass);assert(Q.closed&&~Q.open&&Q.saved==pass);
if pass,assert(Q.symbolic);assert(Q.mask);fprintf('%s: all three params/defaults, symbolic rebind, save, lock & cleanup PASS\n',whichcase);end
rmpath(where);clear fastscope_build_library;
end
""".replace('%s: %s\n\'', '%s: %s\\n\'').replace('cleanup PASS\n\'', 'cleanup PASS\\n\''))

program=(sys.argv[1] if len(sys.argv)>1 else 'octave-cli')
cases="runone('old',0,false);runone('old',1,false);runone('literal',0,true);runone('literal',1,false);runone('new',0,true);runone('new',1,true);"
subprocess.run([program,'-qf','--eval',cases],cwd=d,check=True)
tmp.cleanup()
