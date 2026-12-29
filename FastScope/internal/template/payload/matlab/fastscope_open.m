function runDir = fastscope_open(target,event,value)
% Open live/offline data: fastscope_open, fastscope_open(gcb), or pass run folder.
% Pure notification from the mask workspace after an applied port edit.
% Never open a process, compile/update a diagram, evaluate text, or create a run.
if nargin==3 && ischar(event) && strcmp(event,'configOnly')
    runDir='';
    if validports(value) && isappdata(0,'FastScopeOwnedViews_H10'),notifyconfig(target,double(value));end
    return
end
refreshOnly=nargin==2 && ischar(target) && ischar(event) && strcmp(event,'refreshOnly');
autoStart=nargin==2 && ischar(target) && ischar(event) && strcmp(event,'autoStart');
if nargin==2 && ~refreshOnly && ~autoStart
    % Publicly resolvable timer entry point: works even after clear functions.
    % Only the exact timer created here may drive the ownership registry.
    active=getappdata(0,'FastScopeOwnedTimer_H10');
    if ~isa(target,'timer')||isempty(active)||~isequal(target,active)
        error('FastScope:Owner','Invalid internal timer invocation.');end
    ownerpoll(target,event);runDir='';return
end
owner=[];token='';ports=[];
if nargin>0 && isnumeric(target)&&isscalar(target),target=getfullname(target);end
if nargin<1 || isempty(target), runDir=fastscope_last;
elseif exist(fullfile(target,'manifest.json'),'file')==2,runDir=target;
else
    runDir=fastscope_last(target);
    % Explicit folders (even a current run) are detached historical viewers.
    % Never launch/attach to an unloaded model just to reopen a recording.
    try
        root=bdroot(target);h=get_param(root,'Handle');b=get_param(target,'Handle');
        if strcmp(get_param(root,'BlockDiagramType'),'library')
            open_system(target,'mask');runDir='';return
        end
        if strcmp(get_param(root,'BlockDiagramType'),'model')
            owner=struct('model',h,'object',get_param(h,'Object'),'block',b,'blockObject',get_param(b,'Object'));
        end
    catch
        owner=[];
    end
end
if ~isempty(owner),ports=configuredports(owner.block);end
if isempty(runDir)||exist(fullfile(runDir,'manifest.json'),'file')~=2
    runDir='';
    if isempty(owner)||isempty(ports)
    error('FastScope:NoRun','No FastScope run found. Run the model first or pass a folder containing manifest.json.');
    end
else
    [ok,info]=fileattrib(runDir);if ~ok,error('FastScope:Path','Cannot resolve capture folder.');end
    runDir=info.Name;
end
exe=getpref('FastScope','ViewerExe','');
if ~isempty(exe)
    if isempty(runDir)
        error('FastScope:ExternalViewer','A custom ViewerExe needs a recording. Run the model or use the bundled viewer for a port preview.');
    end
    args={exe,runDir};owner=[]; % A user-specified third-party viewer has no pipe protocol.
else
    folder=fileparts(mfilename('fullpath'));sourceRoot=fileparts(folder);
    script=fullfile(sourceRoot,'viewer','launch_fastscope.py');
    if exist(script,'file')~=2
        bundle=fileparts(fileparts(sourceRoot));
        script=fullfile(bundle,'viewer','launch_fastscope.py');
    end
    if ~exist(script,'file'),error('FastScope:Viewer','Viewer launcher missing: %s',script);end
    if ispc
        def='python'; envpython=fullfile(fileparts(script),'.venv','Scripts','python.exe');
    else
        def='python3'; envpython=fullfile(fileparts(script),'.venv','bin','python');
    end
    if exist(envpython,'file')==2,def=envpython;end
    embedded=fullfile(fileparts(script),'runtime','python.exe');
    if ispc&&exist(embedded,'file')==2,def=embedded;end
    python=getpref('FastScope','Python',def);
    args={python,script};if ~isempty(runDir),args{end+1}=runDir;end
    if ~isempty(owner)
        args{end+1}='--owner-stdin';
        % Use the exact owning block, not stale gcb, manifest paths or a library link.
        % '=' preserves captions beginning with a hyphen in argparse.
        try
            nam=get_param(owner.block,'Name'); mdlname=get_param(owner.model,'Name');
            args=[args {['--scope-name=' nam],['--model-name=' mdlname],['--block-path=' target]}];
        catch
            % Unusual harnesses without Name still open normally.
        end
        if ~isempty(ports),args=[args {'--configured-ports',sprintf('%d',ports)}];end
        if ~isempty(runDir),token=fastscope_cohort('get',target,runDir);end
        if ~isempty(token),args=[args {'--xsync-token',token}];end
    end
end
if ~isempty(owner) && showexisting(owner,runDir,token,ports,~(refreshOnly||autoStart)),return;end
if refreshOnly,return;end
bridge=runDir;
if ~isempty(owner)&&isempty(runDir)&&exist('fastscope_layout','file')==2
    try
        bridge=[tempname '_FastScopePreview'];f=javaObject('java.io.File',bridge);
        if ~f.mkdir(),error('FastScope:Preview','Cannot reserve private layout folder.');end
        % Carry forward pending per-block settings and set the existing SLX
        % PreSave hook's current source. Never create a manifest or samples.
        fastscope_layout('init',owner.block,bridge);
        if exist(fullfile(bridge,'layout.enabled'),'file')==2
            args=[args {'--preview-layout-dir',bridge}];
        else,bridge='';end
    catch err
        bridge='';warning('FastScope:Preview','Preview settings not persistent: %s',err.message);
    end
end
% Never interpolate user paths or model names into a shell command.
cmd=javaObject('java.util.ArrayList');
for i=1:numel(args),cmd.add(javaObject('java.lang.String',args{i}));end
process=javaObject('java.lang.ProcessBuilder',cmd);
process.redirectErrorStream(true);
if isempty(runDir)
    % An empty preview is not a recording. Do not create a fake manifest,
    % touch RecentRuns, or write a file into pwd/the user's model folder.
    log=[tempname '.FastScopeViewer.log'];
else,log=fullfile(runDir,'viewer.log');end
process.redirectOutput(javaObject('java.io.File',log));
if ~isempty(owner),t=ownertimer();end
try
    child=process.start();
catch err
    if ~isempty(owner),ownerpoll(t,[]);end
    rethrow(err);
end
if ~isempty(owner)
    try
        e=struct('version',15,'bridge',bridge,'preview','','previewCheck',0,'clean',false,'ports',ports,'stamp','','owner',owner,'dir',runDir,'child',child,'pipe',child.getOutputStream());
        e=preview(e,ports,true);entries=registry();entries{end+1}=e;setappdata(0,'FastScopeOwnedViews_H10',entries);
    catch err
        try sink=child.getOutputStream();sink.close();catch,end
        ownerpoll(t,[]);rethrow(err);
    end
end
fprintf('FastScope viewer log: %s\n',log);
end


function entries=registry
entries=getappdata(0,'FastScopeOwnedViews_H10');if isempty(entries),entries={};end
end

function t=ownertimer
% Only while owned children exist. No user model or startup/close callback
% is modified. A busy MATLAB delays cleanup until the next event cycle;
% it never falsely expires a live viewer due to a missed heartbeat.
t=getappdata(0,'FastScopeOwnedTimer_H10');
if ~isempty(t)&&isvalid(t)
    if strcmp(get(t,'Running'),'off'),start(t);end
    return
end
t=timer('Name','FastScope viewer ownership','ExecutionMode','fixedSpacing',...
    'Period',1,'StartDelay',1,'BusyMode','drop','TimerFcn',@fastscope_open);
try setappdata(0,'FastScopeOwnedTimer_H10',t);start(t);
catch err
    try delete(t);catch,end
    if isappdata(0,'FastScopeOwnedTimer_H10'),rmappdata(0,'FastScopeOwnedTimer_H10');end
    rethrow(err);
end
end

function yes=alive(child)
% Java 7 in R2016a has exitValue, not Process.isAlive.
try child.exitValue();yes=false;catch,yes=true;end
end

function yes=sameowner(o)
% Identity, not model file name: distinguish close/reopen with reused name,
% two models with equally named blocks, rename, and unsaved diagrams.
try yes=isequal(get_param(o.model,'Object'),o.object);catch,yes=false;end
end

function yes=validports(v)
yes=isnumeric(v)&&isscalar(v)&&isreal(v)&&isfinite(v)&&v==fix(v)&&v>=1&&v<=128;
end

function n=configuredports(block)
% Prefer the applied mask literal. For an expression, read the physical
% port handles Simulink has already installed; never eval or force compile.
n=[];
try v=str2double(get_param(block,'fsPorts'));if validports(v),n=double(v);return;end;catch,end
try p=get_param(block,'PortHandles');v=numel(p.Inport);if validports(v),n=v;end;catch,end
end

function e=sendconfig(e,n)
if isempty(n)||~isfield(e,'ports')||isequal(e.ports,n),return;end
e.pipe.write(int8(sprintf('CONFIG\t%d\n',n)));e.pipe.flush();e.ports=n;
end

function e=preview(e,n,force)
% Never query wiring while a solver is running. Dirty models can remain
% dirty across many edits; sample only the directly connected upstreams at
% most every 3 s, including a quick edit + save between timer ticks.
if isempty(n)||~isfield(e,'preview'),return;end
try
    mdl=e.owner.model;b=e.owner.block;
    if ~strcmp(get_param(mdl,'SimulationStatus'),'stopped'),return;end
    clean=strcmp(get_param(mdl,'Dirty'),'off');t=now*86400;
    if ~force && clean==e.clean && t-e.previewCheck<3,return;end
    [raw,~,~,identity]=fastscope_preview(b,n);e.previewCheck=t;e.clean=clean;
    hint=fastscope_topology('hint',b,e.dir,identity);
    if ~isempty(hint),raw=[raw(1:end-1) hint '}'];end
    if ~strcmp(raw,e.preview)
        hex=lower(reshape(dec2hex(unicode2native(raw,'UTF-8'),2).',1,[]));
        e.pipe.write(int8(['PREVIEW' char(9) hex char(10)]));e.pipe.flush();e.preview=raw;
    end
catch
    % Preview is optional: never fail a mask apply, recording or owner SHOW.
end
end

function notifyconfig(block,n)
% Mask initialization can run on a library or an unowned block. No I/O in
% those cases. Only the exact open block instance can notify its own viewer.
try
    entries=registry();if isempty(entries),return;end
    b=get_param(block,'Handle');
    for k=1:numel(entries)
        e=entries{k};
        if e.owner.block==b && isfield(e,'ports') && sameowner(e.owner) && ...
                isequal(get_param(b,'Object'),e.owner.blockObject) && alive(e.child)
            e=sendconfig(e,n);entries{k}=preview(e,n,true);setappdata(0,'FastScopeOwnedViews_H10',entries);return
        end
    end
catch
    % GUI may have closed; a mask change must never block model edits.
end
end

function yes=showexisting(owner,folder,token,ports,explicit)
yes=false;entries=registry();
for n=1:numel(entries)
    e=entries{n};o=e.owner;
    if o.model~=owner.model||o.block~=owner.block||...
            ~isequal(o.object,owner.object)||~isequal(o.blockObject,owner.blockObject)||~alive(e.child),continue;end
    try
        e=sendconfig(e,ports);
        if isempty(folder)||strcmp(e.dir,folder)
            line=int8([]);if explicit,line=int8([83 72 79 87 10]);end
        else
            if ~isfield(e,'version') || e.version<13,continue;end
            if isempty(token),token='-';end
            hex=lower(reshape(dec2hex(unicode2native(folder,'UTF-8'),2).',1,[]));
            line=int8(['SWITCH' char(9) token char(9) hex char(10)]);
        end
        if ~isempty(line),e.pipe.write(line);e.pipe.flush();end
        if ~isempty(folder)&&~strcmp(e.dir,folder)
            e.dir=folder;e.stamp='';e.preview='';if isfield(e,'bridge'),e.bridge=folder;end
            if explicit,e.pipe.write(int8([83 72 79 87 10]));e.pipe.flush();end
        end
        e=preview(e,ports,true);
        entries{n}=e;
        setappdata(0,'FastScopeOwnedViews_H10',entries);yes=true;return
    catch
        % Window already closed during dispatch. Release *only* its pipe;
        % a fresh window below reopens the same files without touching capture.
        try e.pipe.close();catch,end
    end
end
end

function ownerpoll(t,~)
entries=registry();keep=true(1,numel(entries));
for n=1:numel(entries)
    e=entries{n};
    running=alive(e.child);ownerok=sameowner(e.owner);pending=false;
    if running && ownerok && isfield(e,'ports')
        try
            b=e.owner.block;
            if isequal(get_param(b,'Object'),e.owner.blockObject)&&strcmp(get_param(e.owner.model,'SimulationStatus'),'stopped')
                np=configuredports(b);e=sendconfig(e,np);e=preview(e,np,false);entries{n}=e;
            end
        catch,end
    end
    layoutFolder=e.dir;if isfield(e,'bridge'),layoutFolder=e.bridge;end
    if ownerok&&~isempty(layoutFolder)&&isfield(e,'version')&&e.version>=13
        % The viewer is an external process: its layout change alone does not
        % dirty the model or guarantee Ctrl+S triggers a PreSave callback.
        % Only sync an exact live instance, after simulation has stopped.
        try
            b=e.owner.block;f=javaObject('java.io.File',fullfile(layoutFolder,'layout.current.json'));
            if isequal(get_param(b,'Object'),e.owner.blockObject)&&f.isFile()
                stamp=sprintf('%.0f:%.0f',double(f.lastModified()),double(f.length()));
                if ~strcmp(e.stamp,stamp)
                    if strcmp(get_param(e.owner.model,'SimulationStatus'),'stopped')
                        fastscope_layout('sync',b,layoutFolder);e.stamp=stamp;entries{n}=e;
                    else
                        pending=true;
                    end
                end
            end
        catch
            % Model/linked block may already be closing. No file is deleted.
        end
    end
    if ~ownerok||(~running&&~pending)
        % EOF asks this one Qt window to close normally. When MATLAB itself
        % exits or crashes, Windows closes all these anonymous pipe writers.
        try e.pipe.close();catch,end
        keep(n)=false;
    end
end
entries=entries(keep);setappdata(0,'FastScopeOwnedViews_H10',entries);
if isempty(entries)
    active=getappdata(0,'FastScopeOwnedTimer_H10');
    if ~isempty(active)&&isequal(t,active),rmappdata(0,'FastScopeOwnedTimer_H10');end
    try stop(t);delete(t);catch,end
end
end
