function fastscope_setup_release
% Internal entry point for the offline Windows installer; R2016a Windows x64 edition.
% Input paths and expected release arrive via environment, never eval'ed.
status=getenv('FASTSCOPE_INSTALL_STATUS');stage='validate installation';libBackup='';mexBackup='';stageDir='';didPublish=false;oldDir=pwd;
here=fileparts(mfilename('fullpath'));release=['R' version('-release')];
try
    if isempty(status),error('FastScope:Setup','Missing installer status path.');end
    requested=getenv('FASTSCOPE_EXPECT_RELEASE');root=getenv('FASTSCOPE_INSTALL_ROOT');
    if ~strcmpi(requested,release) || ~strcmpi(release,'R2016a')
        error('FastScope:Release','Expected %s; the process is %s.',requested,release);
    end
    if ~ispc || ~strcmp(computer('arch'),'win64'),error('FastScope:Platform','Requires 64-bit Windows MATLAB.');end
    if ~samepath(here,getenv('FASTSCOPE_INSTALL_MATLAB')) || ~samepath(here,fullfile(root,'releases',requested,'matlab'))
        error('FastScope:Path','Installer and MATLAB payload paths disagree.');end
    if ~license('test','Simulink'),error('FastScope:License','Simulink license not available in %s.',release);end
    addpath(here,'-begin');
    stage='check previous generated files';
    mexpath=fullfile(here,['fastscope_capture.' mexext]);libpath=fullfile(here,'FastScope.slx');
    ownmex=verify_generated(mexpath);ownlib=verify_generated(libpath);
    stamp=[mexpath '.passed-smoke'];
    previouslyPassed=ownmex&&exist(stamp,'file')==2&&strcmp(strtrim(fileread(stamp)),filedigest(mexpath));
    abiFile=[mexpath '.source-abi'];abi=source_abi(here);
    knownAbi='';
    if exist(abiFile,'file')~=0
        knownAbi=strtrim(fileread(abiFile));
        if ~previouslyPassed || isempty(regexp(knownAbi,'^(FSABI1(:[0-9a-f]{64}){5}|FSABI2(:[0-9a-f]{64}){6})$','once')) || ~strcmp(knownAbi(8:71),filedigest(mexpath))
            error('FastScope:Conflict','Unknown or inconsistent source ABI record, kept untouched: %s',abiFile);
        end
    end
    reuse=previouslyPassed && strcmp(knownAbi,['FSABI2:' filedigest_if_present(mexpath) ':' abi]);
    compiler='existing source-matched R2016a MEX, revalidated';
    if reuse && ~samepath(which('fastscope_capture'),mexpath)
        error('FastScope:Shadow','Another MEX shadows the owned binary. Close MATLAB and resolve the conflicting path.');
    end
    if ~reuse
        stage='stage source-matched MEX (old installed binary remains untouched)';
        stageDir=tempname(here);[ok,msg]=mkdir(stageDir);if ~ok,error('FastScope:Temp','%s',msg);end
        compiler=fastscope_compile_2016a(here,stageDir);candidate=fullfile(stageDir,['fastscope_capture.' mexext]);
        cd(stageDir);clear fastscope_capture;rehash;
        if ~samepath(which('fastscope_capture'),candidate),error('FastScope:Shadow','Staged MEX is not first in the MATLAB resolution order.');end
    end
    % Even a prebuilt or existing same-release MEX must pass both simulation tests.
    stage='build Simulink library';
    if ~ownlib || ~library_ready(libpath)
        if ownlib
            % verify_generated succeeded above. Keep both original bytes and
            % ownership evidence until after the new library passes simulation.
            libBackup=backup_library(libpath);
        end
        fastscope_build_library;
        if ~library_ready(libpath),error('FastScope:Library','Scope icon or layout save callback is missing from generated library.');end
        record_generated(libpath);
    end
    stage='validate fixed/variable-step Mux recordings';
    smokeRoot=tempname;oldSmoke=getenv('FASTSCOPE_INTERNAL_SMOKE_DIR');
    onSmoke=onCleanup(@()cleanupsmoke(smokeRoot,oldSmoke));
    setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',smokeRoot);
    load_system('simulink');
    fastscope_smoketest;
    stage='validate matrix and real/imaginary recordings';
    fastscope_smoketest_numeric;
    stage='validate scaled fixed-point recordings if licensed';
    fxVerified=fastscope_smoketest_fixedpoint;
    if fxVerified,fx='Fixed-point: verified against real-world values.';else,fx='Fixed-point: NOT VERIFIED (toolbox/license unavailable).';end
    clear onSmoke;
    stage='validate per-block layout persistence (save, close, reload)';
    check_layout_roundtrip;
    if ~reuse
        stage='publish tested MEX and sidecars';
        cd(oldDir);clear fastscope_capture;rehash;
        if mislocked('fastscope_capture'),error('FastScope:Busy','Cannot release staged MEX. Close MATLAB and retry.');end
        newHash=filedigest(candidate);record_generated(candidate);
        writetext([candidate '.passed-smoke'],newHash);writetext([candidate '.source-abi'],['FSABI2:' newHash ':' abi]);
        mexBackup=backup_mex(mexpath,ownmex);didPublish=true;
        transfer_mex(candidate,mexpath);
        if ~verify_generated(mexpath)||~strcmp(filedigest(mexpath),newHash),error('FastScope:Publish','MEX copy verification failed.');end
        rehash;
        if ~samepath(which('fastscope_capture'),mexpath),error('FastScope:Shadow','Installed MEX lookup is shadowed.');end
    end
    stage='register library for future MATLAB sessions';
    fastscope_register_release(here,release);
    stage='verify release library lookup';
    if ~samepath(which('FastScope.slx'),fullfile(here,'FastScope.slx'))
        error('FastScope:Shadow','Another FastScope library shadows the installed version.');end
    writestatus(status,'OK',sprintf('%s: validated MEX, library and solver smoke tests.\n%s\nCompiler: %s\n%s',release,fx,compiler,here));
    if ~isempty(stageDir),tidystage(stageDir);end
catch err
    if ~isempty(stageDir),cd(oldDir);clear fastscope_capture;rehash;end
    if didPublish
        try
            restore_mex(mexpath,mexBackup);fprintf('Previous MEX state restored from %s.\n',mexBackup);
        catch r
            err=addCause(err,r);
        end
    end
    if ~isempty(stageDir),tidystage(stageDir);end
    if ~isempty(libBackup)
        try
            restore_library(libpath,libBackup);
            fprintf('Restored the previous FastScope library from %s.\n',libBackup);
        catch recovery
            err=addCause(err,recovery); % originals remain in the reported backup folder
        end
    end
    if ~isempty(status)
        writestatus(status,'ERROR',sprintf('%s: %s\n%s',release,stage,getReport(err,'extended','hyperlinks','off')));
    end
    rethrow(err);
end
end
function s=source_abi(here)
files={'fastscope_capture.c','fs_record.h','fs_fxp.h','fastscope_compile_2016a.m','fs_cplx.h'};d=cell(size(files));
for k=1:numel(files),d{k}=filedigest(fullfile(here,files{k}));end
s=strjoin(d,':');
end
function s=filedigest_if_present(p)
s='';if exist(p,'file')~=0,s=filedigest(p);end
end
function writetext(p,s)
[f,msg]=fopen(p,'wb');if f<0,error('FastScope:IO','%s',msg);end
n=fwrite(f,uint8(s),'uint8');r=fclose(f);if n~=numel(s)||r~=0,error('FastScope:IO','Could not write %s.',p);end
end
function suffix=mex_files
suffix={'','.fastscope-checksum','.passed-smoke','.source-abi'};
end
function folder=backup_mex(p,owned)
folder=[tempname(fileparts(p)) '_prior_mex'];[ok,msg]=mkdir(folder);if ~ok,error('FastScope:Backup','%s',msg);end
if owned&&~verify_generated(p),error('FastScope:Conflict','Prior MEX vanished.');end
for suf=mex_files
    src=[p suf{1}];
    if exist(src,'file')~=0
        if ~owned,error('FastScope:Conflict','Unexpected generated file: %s',src);end
        dst=fullfile(folder,['prior.mexw64' suf{1}]);cp(src,dst);
        if ~strcmp(filedigest(src),filedigest(dst)),error('FastScope:Backup','Backup digest mismatch: %s',dst);end
    end
end
fprintf('Original MEX and stamps preserved in %s\n',folder);
end
function transfer_mex(src,dst)
for suf=mex_files
    a=[src suf{1}];b=[dst suf{1}];cp(a,b);
    if ~strcmp(filedigest(a),filedigest(b)),error('FastScope:Publish','Copy mismatch: %s',b);end
end
end
function restore_mex(p,folder)
for suf=mex_files
    b=[p suf{1}];a=fullfile(folder,['prior.mexw64' suf{1}]);
    if exist(a,'file')~=0,cp(a,b);if ~strcmp(filedigest(a),filedigest(b)),error('FastScope:Restore','Rollback mismatch: %s',b);end
    elseif exist(b,'file')~=0,delete(b);end
end
end
function tidystage(p)
if exist(p,'dir')==7,[ok,msg]=rmdir(p,'s');if ~ok,warning('FastScope:Temp','Cannot remove private staging directory %s: %s',p,msg);end;end
end
function same=samepath(a,b)
if isempty(a)||isempty(b),same=false;return;end
fa=javaObject('java.io.File',a);fb=javaObject('java.io.File',b);
same=strcmpi(char(fa.getCanonicalPath()),char(fb.getCanonicalPath()));
end
function writestatus(path,kind,msg)
[f,e]=fopen(path,'wb');if f<0,error('FastScope:Status','Cannot write installer status: %s',e);end
buf=unicode2native(sprintf('%s\n%s\n',kind,msg),'UTF-8');
n=fwrite(f,buf,'uint8');rc=fclose(f);
if n~=numel(buf)||rc~=0,error('FastScope:Status','Failed to write complete installer status.');end
end

function ok=verify_generated(file)
ok=exist(file,'file')~=0;tag=[file '.fastscope-checksum'];
if ~ok,return;end
if exist(tag,'file')~=2 || ~strcmp(strtrim(fileread(tag)),filedigest(file))
    error('FastScope:Conflict','Generated file already exists and is unknown or changed: %s. Kept untouched. Move it aside before retrying.',file);
end
end
function record_generated(file)
tag=[file '.fastscope-checksum'];digest=filedigest(file);
[f,msg]=fopen(tag,'wb');if f<0,error('FastScope:IO','Cannot mark generated file: %s',msg);end
n=fwrite(f,uint8(digest),'uint8');rc=fclose(f);
if n~=numel(digest)||rc~=0,error('FastScope:IO','Cannot persist generated file marker.');end
end
function digest=filedigest(file)
[f,msg]=fopen(file,'rb');if f<0,error('FastScope:IO','%s',msg);end
closer=onCleanup(@()fclose(f));md=javaMethod('getInstance','java.security.MessageDigest','SHA-256');
% In R2016a ferror may report normal EOF as a diagnostic. Do not probe past EOF.
if fseek(f,0,'eof')~=0,error('FastScope:IO','Cannot seek to end of %s.',file);end
total=ftell(f);
if total<0 || fseek(f,0,'bof')~=0,error('FastScope:IO','Cannot determine length or rewind %s.',file);end
remaining=total;
while remaining>0
    requested=min(65536,remaining);[b,count]=fread(f,requested,'*uint8');
    if count~=requested
        msg=ferror(f);
        error('FastScope:IO','Short read of %s: expected %d bytes, got %d. %s',file,requested,count,msg);
    end
    md.update(typecast(b,'int8'));
    remaining=remaining-count;
end
if fseek(f,0,'eof')~=0 || ftell(f)~=total
    error('FastScope:IO','File length changed or cannot be checked: %s.',file);
end
bytes=typecast(md.digest(),'uint8');digest=lower(reshape(dec2hex(bytes,2).',1,[]));clear closer;
end

function cleanupsmoke(folder,original)
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',original);
% folder was generated by tempname in this installer process, never user input.
if exist(folder,'dir')==7
    [ok,msg]=rmdir(folder,'s');if ~ok,warning('FastScope:Temp','Could not remove smoke output: %s',msg);end
end
end

function yes=library_ready(file)
lib='FastScope';openedHere=~bdIsLoaded(lib);
if openedHere
    load_system(file);cl=onCleanup(@()close_system(lib,0));
end
if ~samepath(get_param(lib,'FileName'),file)||strcmp(get_param(lib,'Dirty'),'on')
    error('FastScope:LibraryBusy','A different or modified FastScope library is open. Left unchanged.');
end
cb=get_param([lib '/Scope'],'PreSaveFcn');
yes=strcmp(cb,'fastscope_layout(''save'',gcb);');
if ~yes && ~isempty(strtrim(cb)),error('FastScope:Conflict','Unexpected existing save callback; library left unchanged.');end
% H7's owned library has the callback, but only a plain text mask.
icon=get_param([lib '/Scope'],'MaskDisplay');
oldIcon=strcmp(strtrim(icon),'disp(''FastScope'')');
newIcon=~isempty(strfind(icon,'plot([.13 .87 .87 .13 .13]'));
if ~oldIcon&&~newIcon,error('FastScope:Conflict','Unexpected Scope icon; library left unchanged.');end
yes=yes&&newIcon;
expected='fastscope_cohort(''reset'',gcb);';
for k={'InitFcn','StopFcn'}
    cb=get_param([lib '/Scope'],k{1});
    if ~isempty(strtrim(cb)) && ~strcmp(cb,expected),error('FastScope:Conflict','Unexpected Scope lifecycle callback.');end
    yes=yes&&strcmp(cb,expected);
end
for pair={{'OpenFcn','fastscope_open(gcb);'},{'MaskInitialization','fastscope_open(gcb,''configOnly'',fsPorts);'}}
    names=pair{1};cb=get_param([lib '/Scope'],names{1});
    if ~isempty(strtrim(cb)) && ~strcmp(cb,names{2}),error('FastScope:Conflict','Unexpected Scope UI callback.');end
    yes=yes&&strcmp(cb,names{2});
end
yes=yes&&strcmp(get_param([lib '/Scope'],'MaskSelfModifiable'),'on');
if openedHere,clear cl;end
end
function folder=backup_library(file)
[parent,~,~]=fileparts(file);folder=[tempname(parent) '_previous_FastScope'];
[ok,msg]=mkdir(folder);if ~ok,error('FastScope:Backup','%s',msg);end
cp(file,fullfile(folder,'FastScope.slx'));
cp([file '.fastscope-checksum'],fullfile(folder,'FastScope.slx.fastscope-checksum'));
if ~verify_generated(fullfile(folder,'FastScope.slx')),error('FastScope:Backup','Cannot verify backup: %s',folder);end
fprintf('Previous library and checksum backed up to %s\n',folder);
end
function restore_library(file,folder)
if bdIsLoaded('FastScope')
    if ~samepath(get_param('FastScope','FileName'),file)
        error('FastScope:Restore','Will not close unrelated library. Backup: %s',folder);
    end
    close_system('FastScope',0);
end
old=fullfile(folder,'FastScope.slx');if ~verify_generated(old),error('FastScope:Restore','Backup missing: %s',folder);end
cp(old,file);cp([old '.fastscope-checksum'],[file '.fastscope-checksum']);
if ~verify_generated(file),error('FastScope:Restore','Restored library did not pass ownership check. Backup: %s',folder);end
end
function cp(src,dst)
[ok,msg]=copyfile(src,dst,'f');
if ~ok,error('FastScope:Backup','Copy failed (%s -> %s): %s',src,dst,msg);end
end

function check_layout_roundtrip
% Exercise the *real linked block callback* on a disposable new model.
% Never opens, edits or saves a user project or the sample library itself.
folder=tempname;[ok,msg]=mkdir(folder);if ~ok,error('FastScope:LayoutTest','%s',msg);end
[~,suffix]=fileparts(folder);model=['fs_layout_' regexprep(suffix,'[^A-Za-z0-9_]','_')];
if bdIsLoaded(model),rmdir(folder);error('FastScope:LayoutTest','Temporary model name collision.');end
previous=getenv('FASTSCOPE_INTERNAL_SMOKE_DIR');
cleanup=onCleanup(@()finish_layout_probe(model,folder,previous));
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',''); source=fullfile(folder,[model '.slx']);
first=fullfile(folder,'r1');second=fullfile(folder,'r2');mkdir(first);mkdir(second);
load_system('FastScope');new_system(model);block=[model '/Layout probe'];add_block('FastScope/Scope',block);
if ~strcmp(get_param(block,'LinkStatus'),'resolved'),error('FastScope:LayoutTest','Probe is not library-linked.');end
cb='fastscope_cohort(''reset'',gcb);';
if ~strcmp(get_param(block,'InitFcn'),cb)||~strcmp(get_param(block,'StopFcn'),cb)
    error('FastScope:LayoutTest','Linked Scope lacks current simulation-generation callbacks.');
end
if ~strcmp(get_param(block,'OpenFcn'),'fastscope_open(gcb);')||~strcmp(get_param(block,'MaskSelfModifiable'),'on')
    error('FastScope:LayoutTest','Linked Scope lacks direct-open or configurable ports.');
end
% Do not update or start the diagram. Confirm mask edits reach actual input
% handles of this disposable linked S-function; then save/reload below.
set_param(block,'fsPorts','3');p=get_param(block,'PortHandles');
if numel(p.Inport)~=3,error('FastScope:PortsTest','Linked Scope did not expose 3 inputs after applying its mask value.');end
fastscope_layout('init',block,first);
sample='{"format":"FastScopeLayout1","mode":2,"span":0.01,"records":[{"V":[true,"G1","V"]}]}';
f=fullfile(first,'layout.current.json');[id,msg]=fopen(f,'wb');if id<0,error('FastScope:LayoutTest','%s',msg);end
n=fwrite(id,uint8(sample),'uint8');rc=fclose(id);if rc~=0||n~=numel(sample),error('FastScope:LayoutTest','Cannot write layout fixture.');end
% Do not call the explicit sync action: this checks the block PreSaveFcn.
save_system(model,source);close_system(model,0);clear fastscope_layout
load_system(source);u=get_param(block,'UserData');p=get_param(block,'PortHandles');
if numel(p.Inport)~=3,error('FastScope:PortsTest','Reloaded linked Scope lost its configured input count.');end
if ~strcmp(get_param(block,'LinkStatus'),'resolved')||~strcmp(get_param(block,'UserDataPersistent'),'on')|| ...
        ~isstruct(u)||~isfield(u,'FastScopeLayout')||~isequal(u.FastScopeLayout,sample)
    error('FastScope:LayoutTest','Linked block did not retain its layout on model save/close/reload.');
end
fastscope_layout('init',block,second);initial=fullfile(second,'layout.initial.json');
if exist(initial,'file')~=2||~strcmp(fileread(initial),sample)
    error('FastScope:LayoutTest','Fresh capture failed to restore the embedded layout.');
end
clear cleanup
end
function finish_layout_probe(model,folder,smoke)
setenv('FASTSCOPE_INTERNAL_SMOKE_DIR',smoke);
if bdIsLoaded(model),close_system(model,0);end
if exist(folder,'dir')==7
    [ok,msg]=rmdir(folder,'s');if ~ok,warning('FastScope:Temp','Cannot remove temporary layout model: %s',msg);end
end
end
