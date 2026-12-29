"""Test H7's actual helper functions; Simulink loader substituted, real files/digests."""
import shutil,sys,tempfile,subprocess,hashlib,os,re
from pathlib import Path
src=Path(__file__).resolve().parents[2]/'template/payload/matlab/fastscope_setup_release.m'
s=src.read_text()
with tempfile.TemporaryDirectory(prefix='fs-upgrade-') as td:
    d=Path(td)
    for name in ('library_ready','backup_library','restore_library','cp','filedigest','verify_generated','samepath'):
        a=next(i for i,x in enumerate(s.splitlines(True)) if x.startswith('function ') and re.search(r'\b'+name+r'\(',x))
        lines=s.splitlines(True);b=next((i for i in range(a+1,len(lines)) if lines[i].startswith('function ')),len(lines))
        (d/(name+'.m')).write_text(''.join(lines[a:b]))
    (d/'bdIsLoaded.m').write_text("function v=bdIsLoaded(lib)\nglobal L;v=L.on;end\n")
    (d/'load_system.m').write_text("function load_system(file)\nglobal L;assert(~L.on);L.on=true;L.file=file;L.dirty='off';end\n")
    (d/'get_param.m').write_text("""function v=get_param(b,k)
global L;assert(L.on);
if strcmp(k,'FileName'),v=L.file;elseif strcmp(k,'Dirty'),v=L.dirty;elseif strcmp(k,'PreSaveFcn'),v=fileread(L.file);elseif strcmp(k,'MaskDisplay'),v=L.icon;elseif strcmp(k,'OpenFcn'),v=L.openhook;elseif strcmp(k,'MaskSelfModifiable'),v=L.self;elseif strcmp(k,'MaskInitialization'),v=L.maskinit;elseif any(strcmp(k,{'InitFcn','StopFcn'})),v=L.hook;else,error('mock:unknown','%s',k);end
end
""")
    (d/'close_system.m').write_text("function close_system(varargin)\nglobal L;assert(L.on);L.on=false;end\n")
    f=d/'FastScope.slx';f.write_bytes(b'');(d/'FastScope.slx.fastscope-checksum').write_text(hashlib.sha256(b'').hexdigest())
    (d/'qa.m').write_text("""function qa
global L;L=struct('on',false,'icon','disp(''FastScope'')','hook','','openhook','','self','off','maskinit','');f=fullfile(pwd,'FastScope.slx');tag=[f '.fastscope-checksum'];old=fileread(tag);
assert(verify_generated(f));assert(~library_ready(f)&&~L.on);
bak=backup_library(f);assert(verify_generated(fullfile(bak,'FastScope.slx')));
mut(f,'fastscope_layout(''save'',gcb);');assert(~library_ready(f)&&~L.on);L.icon='plot([.13 .87 .87 .13 .13]';assert(~library_ready(f)&&~L.on);L.hook='fastscope_cohort(''reset'',gcb);';assert(~library_ready(f)&&~L.on);L.openhook='fastscope_open(gcb);';L.maskinit='fastscope_open(gcb,''configOnly'',fsPorts);';L.self='on';assert(library_ready(f)&&~L.on);
mut(f,'unrelatedCallback');try library_ready(f);error('no refusal');catch e,assert(strcmp(e.identifier,'FastScope:Conflict'));end
mut(tag,'changed');restore_library(f,bak);assert(verify_generated(f)&&isempty(fileread(f))&&isequal(fileread(tag),old));
L.on=true;L.file='wrong.slx';L.dirty='off';try library_ready(f);error('no refusal');catch e,assert(strcmp(e.identifier,'FastScope:LibraryBusy'));end;assert(L.on);
L.file=f;L.dirty='on';try library_ready(f);error('no refusal');catch e,assert(strcmp(e.identifier,'FastScope:LibraryBusy'));end;assert(L.on);
L.on=false;mut(f,'user edit');try verify_generated(f);error('no refusal');catch e,assert(strcmp(e.identifier,'FastScope:Conflict'));end
disp('PASS: owned H6/H7 detected; H8 reused; paired backups and rollback; dirty, unrelated library, foreign callback and edited bytes refused');
end
function mut(f,s)
id=fopen(f,'wb');fwrite(id,uint8(s));fclose(id);end
""")
    subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=d,check=True,env=dict(os.environ,HOME=str(d)))
