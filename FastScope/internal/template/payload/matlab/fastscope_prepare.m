function files = fastscope_prepare(block,widths,labels,live,fxp,cplx,shapes)
if nargin<5,fxp=zeros(size(widths));end
if nargin<6,cplx=zeros(size(widths));end
if nargin<7,shapes=cell(1,numel(widths));end
% Internal: called once from the S-function at simulation start.
if ~ischar(labels), error('FastScope:Names','Channel names must be text.'); end
% Claim the exact Simulink generation before allocating its shared parent.
token='';if isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),token=fastscope_cohort('start',block,'');end
runDir=recordfolder(block,token);
n = numel(widths);
names = cell(1,n);verified=cell(1,n);
if ~isempty(strtrim(labels))
    specs = regexp(labels,';','split');
    if numel(specs)~=n, error('FastScope:Names','Provide one group per port separated by semicolons, or clear all names for automatic labels.'); end
else
    specs = repmat({''},1,n);
end
% Resolve display fallbacks once; never use these as canonical names for
% previously valid captures. Only newly supported blank manual slots use them.
static=cell(1,n);singleLeaf=false(1,n);identity=cell(1,n);
try [~,static,singleLeaf,identity]=fastscope_preview(block,n,specs,widths);catch,end
for p=1:n
    w=widths(p);
    [auto,actual]=autonames(block,p,w);verified{p}=actual;
    if ~isempty(strtrim(specs{p}))
        names{p} = strtrim(regexp(specs{p},',','split'));
        if numel(names{p})~=w
            error('FastScope:Names','Port %d has width %d. Provide exactly %d comma-separated slots.',p,w,w);
        end
        gaps=cellfun('isempty',names{p});
        if any(gaps)
            if numel(static{p})==w,fill=static{p};else,fill=expandname(sprintf('P%d',p),w);end
            missing=unnamed(fill,p);use=missing&actual;
            fill(use)=auto(use);names{p}(gaps)=fill(gaps);
        end
    else
        names{p}=auto;
    end
end
names = disambiguate_auto(names,specs);
groups = cell(1,n); files = cell(1,n+1);
% Display hints only: all actual samples still have their original timestamps
% and are stored as doubles. Never infer logic from names or 0/1 samples.
types=prop(block,'CompiledPortDataTypes',struct());
rt=prop(block,'RuntimeObject',[]);
ports=prop(block,'PortHandles',struct());
for p=1:n
    filename=sprintf('group%d.bin',p-1);
    files{p}=fullfile(runDir,filename);
    [fid,msg]=fopen(files{p},'wb'); if fid<0, error('%s',msg); end
    if fclose(fid)~=0, error('FastScope:IO','Failed to close new group file.'); end
    physical=names{p};
    if cplx(p),physical=splitcomplex(physical);end
    quoted=cellfun(@quotejson,physical,'UniformOutput',false);
    [dtype,kind,interp]=displayinfo(types,rt,ports,p);
    if fxp(p)==2,dtype='boolean';interp='hold';
    elseif fxp(p)==3,dtype='scaled-double';
    elseif fxp(p)==1||fxp(p)==4,dtype='fixed-point';end
    groups{p}=['{"file":' quotejson(filename) ',"names":[' strjoin(quoted,',') ...
        '],"dtype":' quotejson(dtype) ',"sampleKind":' quotejson(kind) ...
        ',"interpolation":' quotejson(interp) channelmeta(shapes{p},cplx(p),fxp(p)) wirehint(ports,p,identity{p}) captions(static{p},singleLeaf(p),specs{p},names{p},p,widths(p),verified{p},cplx(p)) '}'];
end
uid=javaMethod('randomUUID','java.util.UUID');uid=char(uid.toString());
manifest=['{"version":1,"run_id":' quotejson(uid) ',"groups":[' strjoin(groups,',') ']}'];
tmp=fullfile(runDir,'manifest.tmp');
[fid,msg]=fopen(tmp,'wb'); if fid<0, error('%s',msg); end
nWritten=fwrite(fid,uint8(manifest),'uint8'); result=fclose(fid);
if result~=0||nWritten~=numel(manifest), error('FastScope:IO','Manifest write failed.'); end
[ok,msg]=movefile(tmp,fullfile(runDir,'manifest.json')); if ~ok,error('%s',msg);end
files{n+1}=fullfile(runDir,'done');
if isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),fastscope_layout('init',block,runDir);end
if isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),fastscope_cohort('bind',block,runDir);end
fastscope_last(block,runDir);
if isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),fastscope_topology('bind',block,runDir,identity,uid);end
fprintf('FastScope [%s]: %s\n',block,runDir);
if isequal(live,true)||isequal(live,1)||strcmpi(live,'on')
    try fastscope_open(block,'autoStart'); catch err
        warning('FastScope:Viewer','Viewer launch failed: %s. Recording continues; call fastscope_open later.',err.message);
    end
elseif isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR'))
    % With automatic launch disabled, only update an ALREADY open owned view.
    try fastscope_open(block,'refreshOnly');catch err
        fprintf(2,'FastScope: existing viewer not refreshed: %s\n',err.message);
    end
end
end

function folder=recordfolder(block,token)
% bdroot(block) is the *owning* diagram (including a referenced model),
% never gcs, the current folder, the reference library, or the top caller.
legacy=fullfile(tempdir,'FastScopeRuns'); forced=getenv('FASTSCOPE_INTERNAL_SMOKE_DIR');
mdl='';file='';leaf='Scope';
try mdl=bdroot(block);file=get_param(mdl,'FileName');catch,end
try leaf=get_param(block,'Name');catch,end
if isempty(mdl)||~ischar(mdl),mdl='model';end
tag=shortname(leaf);
if ~isempty(forced),folder=allocate(forced,tag,block,token);return;end
pref='';if ispref('FastScope','RunRoot'),pref=getpref('FastScope','RunRoot');end
% Older getpref(group,name,default) silently SAVED the temporary default.
% Recognize it without modifying preferences. 'temp' explicitly opts into temp.
if ischar(pref)&&strcmp(pref,'temp'),folder=allocate(legacy,tag,block,token);return;end
if ischar(pref)&&~isempty(strtrim(pref))&&~strcmp(pref,legacy)
    % An explicit destination is a user instruction; do not redirect silently.
    folder=allocate(pref,tag,block,token);return
end
reason='model has no saved file';
if ischar(file)&&~isempty(file)&&exist(file,'file')~=0
    project=fileparts(file);
    if ~isempty(project)
        try folder=allocate(fullfile(project,'FastScopeRuns'),tag,block,token);return
        catch err,reason=err.message;end
    end
end
folder=allocate(legacy,tag,block,token);
fprintf(2,'FastScope [%s]: using temporary recording folder (%s): %s\n',block,reason,folder);
end

function s=shortname(s)
if ~ischar(s)||isempty(s),s='scope';end
s=regexprep(s,'[<>:"/\\|?*\x00-\x1F]','_');
if numel(s)>24,s=s(1:24);if double(s(end))>=55296&&double(s(end))<=56319,s(end)=[];end;end
% Avoid Windows trailing dot/space aliases and reserved device names.
s=regexprep(s,'[. ]+$','');if isempty(s),s='Scope';end
if ~isempty(regexpi(s,'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])($|\.)','once')),s=['_' s];end
end

function folder=allocate(root,tag,block,token)
if exist(root,'dir')~=7
    [ok,msg]=mkdir(root);if ~ok,error('FastScope:Folder','Cannot create %s: %s',root,msg);end
end
% A fresh parent is reserved, never inferred by matching wall-clock times.
% Only the in-process generation registry can reuse a parent. Separate MATLAB
% processes claim separate folders even if they start in the same second.
jf=javaObject('java.io.File',root);root=char(jf.getCanonicalPath());parent='';
if ~isempty(token),parent=fastscope_cohort('parent',block,{token,root});end
if isempty(parent)||exist(parent,'dir')~=7
    parent=claim(root,datestr(now,'yymmdd_HHMMSS'));
    if ~isempty(token),fastscope_cohort('setparent',block,{token,root,parent});end
end
folder=claim(parent,tag);
% The real staging filename will be replaced by the final complete manifest.
% Probe a write AND close rather than relying on Windows file attributes.
[f,msg]=fopen(fullfile(folder,'manifest.tmp'),'wb');
if f<0,error('FastScope:Folder','Cannot write %s: %s',folder,msg);end
n=fwrite(f,uint8('{}'),'uint8');rc=fclose(f);
if n~=2||rc~=0,error('FastScope:Folder','Write probe failed in %s',folder);end
end

function folder=claim(parent,base)
for n=1:10000
    leaf=base;if n>1,leaf=sprintf('%s_%d',base,n);end
    folder=fullfile(parent,leaf);
    if ispc && numel(fullfile(folder,'layout.current.json'))>=260
        error('FastScope:Folder','Capture path exceeds legacy Windows path limit: %s',folder);
    end
    jf=javaObject('java.io.File',folder);
    if jf.mkdir(),return;end
    if ~jf.exists(),error('FastScope:Folder','Cannot create new recording folder in %s.',parent);end
end
error('FastScope:Folder','No free recording folder name in %s.',parent);
end

function text=captions(rows,leaf,manual,raw,p,w,verified,cplx)
text='';
if numel(rows)==w,d=rows;
elseif ~isempty(strtrim(manual)),d=raw;
elseif numel(rows)==1&&leaf,d=expandname(rows{1},w);
elseif isempty(rows),return;
else
    base=native2unicode(uint8([230 156 170 229 145 189 229 144 141 228 191 161 229 143 183]),'UTF-8');
    d=expandname(sprintf('%s (P%d)',base,p),w);
end
% Never replace a resolved real signal name with a preview placeholder.
% Canonical labels can also contain inferred source-block descriptions, so
% explicitly require proof from the compiled signal/port resolver.
missing=unnamed(d,p)&verified;
if ~isempty(strtrim(manual))
    supplied=strtrim(regexp(manual,',','split'));
    if numel(supplied)==w,missing=missing&cellfun('isempty',supplied);end
end
d(missing)=raw(missing);
if cplx,d=splitcomplex(d);end
q=cellfun(@quotejson,d,'UniformOutput',false);
text=[',"displayNames":[' strjoin(q,',') ']'];
end

function out=splitcomplex(names)
out=cell(1,2*numel(names));
for k=1:numel(names),out{2*k-1}=[names{k} '.Re'];out{2*k}=[names{k} '.Im'];end
end

function txt=channelmeta(shape,cplx,fxp)
txt='';
if isnumeric(shape)&&isvector(shape)&&~isempty(shape)&&all(isfinite(shape))&&all(shape>=1)&&all(shape==fix(shape))
    if numel(shape)>2||sum(shape>1)>1||cplx
        q=arrayfun(@(x)sprintf('%d',x),shape,'UniformOutput',false);
        txt=[txt ',"shape":[' strjoin(q,',') ']']; % MATLAB column-major element order
    end
end
if cplx,txt=[txt ',"complex":true'];end
if fxp==4,txt=[txt ',"precision":"binary64-rounded"'];end
end

function missing=unnamed(rows,p)
base=native2unicode(uint8([230 156 170 229 145 189 229 144 141 228 191 161 229 143 183]),'UTF-8');
base=sprintf('%s (P%d)',base,p);
missing=strcmp(rows,base)|strncmp(rows,[base '['],numel(base)+1);
end

function text=wirehint(ports,p,identity)
% Advisory physical connection at mdlStart. Missing/invalid API values are
% unknown (field omitted), never evidence for dropping a recorded waveform.
text='';
if ~isempty(identity),text=',"connected":true';return;end
if ~isstruct(ports)||~isfield(ports,'Inport')||p>numel(ports.Inport),return;end
line=prop(ports.Inport(p),'Line',[]);
if isequal(line,-1),text=',"connected":false';return;end
seen=[];
while validhandle(line)&&~any(seen==line)&&numel(seen)<32
    seen(end+1)=line; %#ok<AGROW>
    op=prop(line,'SrcPortHandle',[]);src=prop(line,'SrcBlockHandle',[]);
    if validhandle(op)||validhandle(src),text=',"connected":true';return;end
    line=prop(line,'LineParent',[]);
    if isequal(line,-1)&&isequal(op,-1)&&isequal(src,-1),text=',"connected":false';return;end
end
end

function [dt,kind,style]=displayinfo(types,rt,ports,p)
dt='unknown'; kind='unknown'; style='unknown'; st=[]; ph=[];
if isstruct(ports)&&isfield(ports,'Inport')&&numel(ports.Inport)>=p,ph=ports.Inport(p);end
raw='';
if isstruct(types)&&isfield(types,'Inport')&&iscell(types.Inport)&&numel(types.Inport)>=p
    raw=types.Inport{p};
end
if isempty(raw)&&~isempty(ph),raw=prop(ph,'CompiledPortDataType','');end
if ischar(raw)&&any(strcmpi(raw,{'double','single','uint8','int8','uint16','int16','uint32','int32','boolean','logical'}))
    dt=lower(raw);if strcmp(dt,'logical'),dt='boolean';end
end
% A multirate block's CompiledSampleTime array is NOT in port order.
% Query this exact port via the runtime object (supported since R2013b).
try st=rt.InputPort(p).SampleTime;catch,end
if isempty(st)&&~isempty(ph),st=prop(ph,'CompiledSampleTime',[]);end
if isnumeric(st)&&isreal(st)&&isvector(st)&&numel(st)==2
    if st(1)>0,kind='discrete';elseif st(1)==0,kind='continuous';end
end
if strcmp(dt,'boolean')||strcmp(kind,'discrete'),style='hold';
elseif strcmp(kind,'continuous'),style='linear';end
end

function [names,verified]=autonames(block,p,w)
names=expandname(sprintf('P%d',p),w);verified=false(1,w);
try
    [names,verified]=traceinput(block,p,w,names,false,[],0);
catch
    % Metadata is optional: keep stable channel numbers if an API is unavailable.
end
end

function [out,verified]=traceinput(block,p,w,fallback,hasLabel,visited,depth)
out=fallback;verified=repmat(hasLabel,1,w);
if depth>=24,return;end
ports=prop(block,'PortHandles',struct());
if ~isfield(ports,'Inport') || p>numel(ports.Inport),return;end
dest=ports.Inport(p);
line=prop(dest,'Line',-1); lbl='';derived='';src=-1;op=-1; seen=[];
% A destination can reference a branch segment with no label or source of its own.
while validhandle(line) && ~any(seen==line) && numel(seen)<64
    seen(end+1)=line; %#ok<AGROW>
    if isempty(lbl),lbl=cleanname(prop(line,'Name',''));end
    if isempty(derived),derived=cleanname(prop(line,'SignalNameFromLabel',''));end
    if ~validhandle(op),op=prop(line,'SrcPortHandle',-1);end
    if ~validhandle(src),src=prop(line,'SrcBlockHandle',-1);end
    line=prop(line,'LineParent',-1);
end
if ~validhandle(src) && validhandle(op)
    par=prop(op,'Parent','');if ischar(par)&&~isempty(par),src=prop(par,'Handle',-1);end
end
% PortConnectivity reports a zero-based SrcPort; this avoids guessing from
% graphical line segments if the root line is unavailable during mdlStart.
if ~validhandle(src) || ~validhandle(op)
    pc=prop(block,'PortConnectivity',[]);
    if isstruct(pc)&&numel(pc)>=p&&isfield(pc,'SrcBlock')&&validhandle(pc(p).SrcBlock)
        if ~validhandle(src),src=pc(p).SrcBlock;end
        if ~validhandle(op)&&isequal(src,pc(p).SrcBlock)&&isfield(pc,'SrcPort')
            h=prop(src,'PortHandles',struct());k=pc(p).SrcPort;
            if isnumeric(k)&&isscalar(k)&&k>=0&&isfield(h,'Outport')&&k<numel(h.Outport),op=h.Outport(k+1);end
        end
    end
end
if isempty(lbl),lbl=derived;end
if isempty(lbl)
    inNames=prop(block,'InputSignalNames',{});
    if iscell(inNames)&&numel(inNames)>=p,lbl=cleanname(inNames{p});end
end
if isempty(lbl)&&validhandle(op)
    lbl=cleanname(prop(op,'SignalNameFromLabel',''));
    if isempty(lbl)
        portName=cleanname(prop(op,'Name',''));
        if isempty(regexpi(portName,'^(\d+|out(port)?\s*\d*|port\s*\d+)$','once')),lbl=portName;end
    end
end
if ~isempty(lbl),out=expandname(lbl,w);hasLabel=true;verified(:)=true;end
if ~validhandle(src)||any(visited==src),return;end
kind=prop(src,'BlockType','');
if strcmp(kind,'Mux')
    ports=prop(src,'PortHandles',struct());if ~isfield(ports,'Inport'),return;end
    count=numel(ports.Inport); widths=prop(src,'CompiledPortWidths',struct());v=[];
    if isstruct(widths)&&isfield(widths,'Inport'),v=widths.Inport;end
    if ~validwidths(v,count,w)
        v=zeros(1,count);
        for j=1:count
            q=prop(ports.Inport(j),'CompiledPortWidth',[]);if isnumeric(q)&&isscalar(q),v(j)=q;end
        end
    end
    if ~validwidths(v,count,w)
        if count==w, v=ones(1,count); % positive channel widths imply all scalar
        elseif count==1, v=w;
        else, return; % cannot map child names to vector elements with certainty
        end
    end
    start=1;
    for k=1:count
        idx=start:start+v(k)-1;
        [part,known]=traceinput(src,k,v(k),out(idx),hasLabel,[visited src],depth+1);
        out(idx)=part;verified(idx)=known;
        start=start+v(k);
    end
elseif ~hasLabel
    % This is an inferred source description, not a fabricated wire label.
    base='';
    if strcmp(kind,'From'),base=cleanname(prop(src,'GotoTag',''));if ~isempty(base),verified(:)=true;end;end
    if isempty(base),base=cleanname(prop(src,'Name',''));end
    if isempty(base),return;end
    ports=prop(src,'PortHandles',struct());
    if isfield(ports,'Outport') && numel(ports.Outport)>1
        n=find(ports.Outport==op,1);
        if isempty(n),return;end % do not misidentify a multi-output source
        base=sprintf('%s:%d',base,n);
    end
    out=expandname(base,w);
end
end

function ok=validwidths(v,n,w)
ok=isnumeric(v)&&isvector(v)&&numel(v)==n&&all(isfinite(v))&&all(v>=1)&&all(v==floor(v))&&sum(v)==w;
end
function ok=validhandle(v)
ok=isnumeric(v)&&isscalar(v)&&isfinite(v)&&v>0;
end
function v=prop(h,key,default)
try v=get_param(h,key); catch, v=default;end
end
function s=cleanname(v)
s='';
if ~ischar(v)||size(v,1)>1,return;end
s=strtrim(regexprep(v,'[\r\n]+',' '));
if numel(s)>2&&s(1)=='<'&&s(end)=='>',s=strtrim(s(2:end-1));end
if any(strcmp(s,{'<','<>','>'})),s='';end
end
function out=expandname(base,w)
if w==1,out={base};else,out=arrayfun(@(k)sprintf('%s[%d]',base,k),1:w,'UniformOutput',false);end
end
function names=disambiguate_auto(names,specs)
used=containers.Map('KeyType','char','ValueType','double');
for p=1:numel(specs)
    if ~isempty(strtrim(specs{p})),for k=1:numel(names{p}),used(names{p}{k})=1;end;end
end
for p=1:numel(specs)
    if ~isempty(strtrim(specs{p})),continue;end
    for k=1:numel(names{p})
        s=names{p}{k};
        if isKey(used,s)
            s=sprintf('%s [P%d:%d]',s,p,k);
            while isKey(used,s),s=[s '#'];end %#ok<AGROW>
            names{p}{k}=s;
        end
        used(s)=1;
    end
end
end

function s=quotejson(in)
% ASCII-only JSON; encode each UTF-16 code unit (including surrogate pairs).
v=double(uint16(in)); pieces=cell(1,numel(v));
for i=1:numel(v)
    c=v(i);
    if c==34,pieces{i}='\"';elseif c==92,pieces{i}='\\';
    elseif c>=32 && c<127,pieces{i}=char(c);
    else,pieces{i}=sprintf('\\u%04x',c);end
end
s=['"' [pieces{:}] '"'];
end
