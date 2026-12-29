"""Real file I/O and shipped H12 prepare in GNU Octave; only Simulink is mocked."""
import os,sys,tempfile,shutil,subprocess
from pathlib import Path
m=Path(__file__).resolve().parents[2]/'template/payload/matlab'
with tempfile.TemporaryDirectory(prefix='fs-H12-') as td:
 d=Path(td)
 for fn in ['fastscope_prepare.m','fastscope_last.m','fastscope_cohort.m','fastscope_preview.m','fastscope_topology.m']:shutil.copy(m/fn,d)
 (d/'fastscope_open.m').write_text('function fastscope_open(varargin),end')
 (d/'fastscope_layout.m').write_text('function fastscope_layout(varargin),end')
 (d/'bdroot.m').write_text("function m=bdroot(b),m=b(1:find(b=='/',1)-1);end")
 (d/'get_param.m').write_text("""function v=get_param(b,k)
global MD;
if strcmp(k,'FileName') && ischar(b),v=MD.(b);
elseif strcmp(k,'PortHandles')&&ischar(b),v=struct('Inport',[10,11,12,13]);
elseif strcmp(k,'Line')&&isequal(b,10),v=22;
elseif strcmp(k,'Line')&&isequal(b,11),v=-1;
elseif strcmp(k,'Line')&&isequal(b,13),v=23;
elseif strcmp(k,'SrcPortHandle')&&isequal(b,22),v=66;
elseif any(strcmp(k,{'SrcPortHandle','SrcBlockHandle','LineParent'}))&&isequal(b,23),v=-1;
elseif strcmp(k,'SrcBlockHandle')&&isequal(b,22),v=65;
elseif strcmp(k,'BlockType')&&isequal(b,65),v='Gain';
elseif strcmp(k,'Name')&&isequal(b,22),v='gh';
elseif strcmp(k,'Name'),v='Gate Scope';
elseif strcmp(k,'BlockDiagramType'),v='model';
elseif any(strcmp(k,{'InitFcn','StopFcn'})),v='fastscope_cohort(''reset'',gcb);';
elseif strcmp(k,'Handle'),v=sum(double(b).*(1:numel(b)));elseif strcmp(k,'Object'),v=b;
else,error('no prop');end;end
""")
 (d/'qa.m').write_text("""function qa
global MD; top=fullfile(pwd,'电源 A');sub=fullfile(pwd,'控制 器');mkdir(top);mkdir(sub);
MD=struct('Top',fullfile(top,'Top.slx'),'Ref',fullfile(sub,'Ref.slx'),'New','');
touch(MD.Top);touch(MD.Ref);l=fullfile(tempdir,'FastScopeRuns');
before=pwd;b='Ref/Sub/Gate';p=capture(b);
assert(strcmp(fileparts(fileparts(p)),fullfile(sub,'FastScopeRuns')) && strcmp(p(end-9:end),'Gate Scope'));assert(~exist(fullfile(top,'FastScopeRuns'),'dir'));
touch(fullfile(p,'old_marker'));p2=capture('Ref/Else/Gate');
assert(strcmp(fileparts(p),fileparts(p2)));[~,nm]=fileparts(p2);assert(strcmp(nm,'Gate Scope_2'));
q=capture(b);assert(~strcmp(fileparts(q),fileparts(p)));assert(~strcmp(p,q)&&exist(fullfile(p,'old_marker'),'file')==2);
setpref('FastScope','RunRoot',l);q=capture('Top/Scope');assert(strcmp(fileparts(fileparts(q)),fullfile(top,'FastScopeRuns')));rmpref('FastScope','RunRoot');
out=evalc('q=capture(''New/S'');');assert(strcmp(fileparts(fileparts(q)),l)&&~isempty(strfind(out,'temporary recording')));
% Make the project's output folder unavailable using an actual file collision.
ro=fullfile(pwd,'blocked');mkdir(ro);MD.Blocked=fullfile(ro,'Blocked.slx');touch(MD.Blocked);touch(fullfile(ro,'FastScopeRuns'));
out=evalc('q=capture(''Blocked/S'');');assert(strcmp(fileparts(fileparts(q)),l)&&~isempty(strfind(out,'temporary recording')));
% Real filesystem permissions (run as unprivileged account).
ro2=fullfile(pwd,'readonly');mkdir(ro2);MD.RO=fullfile(ro2,'RO.slx');touch(MD.RO);
if isunix,system(['chmod 0555 "' ro2 '"']);out=evalc('q=capture(''RO/S'');');system(['chmod 0755 "' ro2 '"']);assert(strcmp(fileparts(fileparts(q)),l));end
override=fullfile(pwd,'explicit');setpref('FastScope','RunRoot',override);q=capture('Top/S');assert(strcmp(fileparts(fileparts(q)),override));
setpref('FastScope','RunRoot','temp');q=capture('Top/S');assert(strcmp(fileparts(fileparts(q)),l));
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',fullfile(pwd,'isolated'));q=capture('Top/S');assert(strcmp(fileparts(fileparts(q)),getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')));
files=fastscope_prepare('Top/S',[1 1 1 1],'on;off;unknown;dangling',false);
txt=fileread(fullfile(fileparts(files{1}),'manifest.json'));assert(numel(strfind(txt,'"connected":true'))==1&&numel(strfind(txt,'"connected":false'))==2);
assert(~isempty(strfind(txt,'"displayNames":["on"]')));
files2=fastscope_prepare('Top/S',2,'',false);tx=fileread(fullfile(fileparts(files2{1}),'manifest.json'));assert(~isempty(strfind(tx,'"displayNames":["gh[1]","gh[2]"]')));
assert(numel(files)==5&&all(cellfun(@(f)exist(f,'file')==2,files(1:4))));disp('PASS fresh groups: wired true, no Line false, unreadable omitted, dangling false; all binary groups retained.');
assert(strcmp(before,pwd));disp('PASS saved/ref model own directory, Unicode + spaces, 2x unique and non-overwrite, old fallback pref, unsaved/read-only or obstructed project, explicit override/temp, smoke isolation.');
end
function p=capture(b),files=fastscope_prepare(b,1,'gate',false);p=fileparts(files{1});assert(exist(fullfile(p,'manifest.json'),'file')==2&&exist(files{1},'file')==2);end
function touch(f),id=fopen(f,'w');assert(id>0);fclose(id);end
""")
 env=dict(os.environ,HOME=td,TMPDIR=td,FASTSCOPE_INTERNAL_SMOKE_DIR='')
 subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','--no-history','-qf','--eval','qa'],cwd=d,env=env,check=True)
