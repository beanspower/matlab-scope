function fastscope_layout(action,block,runDir)
% Bridge a single FastScope block to its latest live viewer. No model is saved
% here. Works with R2016a (no jsondecode). No model callback is replaced.
% Explicit fallback after a run: select the block, fastscope_layout('save',gcb)
% then save its model normally. Deliberately does not modify files at close.
store='FastScopeLayoutRegistry_H13';
if ~isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),return;end
try
    if strcmp(get_param(bdroot(block),'BlockDiagramType'),'library'),return;end
    h=get_param(block,'Handle'); obj=get_param(h,'Object'); key=sprintf('%.17g',h);
    runs=getappdata(0,store);
    if isempty(runs),runs=containers.Map('KeyType','char','ValueType','any');end
    prior=[];
    if isKey(runs,key)
        t=runs(key);
        if isequal(t.obj,obj),prior=t;else,remove(runs,key);end
    end
    if strcmp(action,'init')
        u=getuserdata(h); stored='';
        if isfield(u,'FastScopeLayout') && ~isempty(u.FastScopeLayout)
            stored=checktext(u.FastScopeLayout);
        end
        if ~isempty(prior)
            pending=current(prior);if ~isempty(pending),stored=pending;end
        end
        if ~isempty(stored),writeonce(fullfile(runDir,'layout.initial.json'),unicode2native(stored,'UTF-8'));end
        writeonce(fullfile(runDir,'layout.enabled'),uint8([]));
        runs(key)=struct('obj',obj,'folder',runDir,'seed',stored);setappdata(0,store,runs);
    elseif strcmp(action,'save')||strcmp(action,'sync')
        if isempty(prior),return;end
        if strcmp(action,'sync') && (~strcmp(prior.folder,runDir)||~strcmp(get_param(bdroot(block),'SimulationStatus'),'stopped')),return;end
        content=current(prior);if isempty(content),return;end
        u=getuserdata(h);
        if isfield(u,'FastScopeLayout') && isequal(u.FastScopeLayout,content) && strcmp(get_param(h,'UserDataPersistent'),'on'),return;end
        u.FastScopeLayout=content;
        set_param(h,'UserData',u,'UserDataPersistent','on');
        if strcmp(action,'sync'),set_param(bdroot(block),'Dirty','on');end
    else
        error('FastScope:Layout','Unknown action.');
    end
catch err
    % A malformed/stale layout must NEVER prevent acquisition or model saving.
    % Avoid warning-as-error preference interrupting PreSaveFcn.
    try warning('FastScope:Layout','Viewer layout not synchronized: %s',err.message);
    catch,fprintf(2,'FastScope layout not synchronized: %s\n',err.message);end
end
end
function u=getuserdata(h)
u=get_param(h,'UserData');
if isequal(u,[]),u=struct();end
if ~isstruct(u)||numel(u)~=1,error('FastScope:LayoutConflict','Block UserData is not a scalar structure; left untouched.');end
other=setdiff(fieldnames(u),{'FastScopeLayout'});
if ~isempty(other)&&~strcmp(get_param(h,'UserDataPersistent'),'on')
    error('FastScope:LayoutConflict','Block contains other transient UserData; refusing to persist it.');
end
end
function s=current(t)
f=fullfile(t.folder,'layout.current.json');
if exist(f,'file')~=2,s=t.seed;return;end
[id,m]=fopen(f,'rb');if id<0,error('FastScope:LayoutIO','Cannot read layout: %s',m);end
c=onCleanup(@()fclose(id));
if fseek(id,0,'eof')~=0,error('FastScope:LayoutIO','Cannot seek layout.');end
n=ftell(id);if n<=0||n>1048576||fseek(id,0,'bof')~=0,error('FastScope:LayoutIO','Empty, oversized or unreadable layout.');end
[b,k]=fread(id,n,'*uint8');if k~=n,error('FastScope:LayoutIO','Incomplete layout.');end
b=b';s=native2unicode(b,'UTF-8');
if ~isequal(uint8(unicode2native(s,'UTF-8')),b),error('FastScope:LayoutIO','Invalid UTF-8 layout.');end
s=checktext(s);clear c;
end
function writeonce(f,b)
if exist(f,'file'),error('FastScope:LayoutIO','Layout transfer target already exists.');end
tmp=tempname(fileparts(f));clearer=onCleanup(@()removefile(tmp));
[id,m]=fopen(tmp,'wb');if id<0,error('FastScope:LayoutIO','Cannot create layout transfer file: %s',m);end
n=fwrite(id,b,'uint8');rc=fclose(id);if n~=numel(b)||rc~=0,error('FastScope:LayoutIO','Incomplete layout write.');end
[ok,m]=movefile(tmp,f);if ~ok,error('FastScope:LayoutIO','%s',m);end
clear clearer
end
function removefile(f)
if exist(f,'file')==2,delete(f);end
end
function s=checktext(s)
% Tokenize once: whitelist JSON syntax. Never interpret strings as MATLAB
% expressions, file names or callbacks. Viewer validates channel/plot fields.
if ~ischar(s)||size(s,1)~=1||numel(s)>1048576||numel(unicode2native(s,'UTF-8'))>1048576
    error('FastScope:LayoutJSON','Not bounded layout text.');
end
pat='"(?:[^"\\\x00-\x1F]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"|[{}\[\]:,]|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|true|false|null|[ \t\r\n]+';
[t,first,last]=regexp(s,pat,'match','start','end');
if isempty(t)||first(1)~=1||last(end)~=length(s)||any(first(2:end)~=last(1:end-1)+1)
    error('FastScope:LayoutJSON','Invalid JSON bytes.');end
t=t(~cellfun(@(x)any(x(1)==[32 9 10 13]),t));i=1;seen=false;
if isempty(t)||~strcmp(t{1},'{'),bad();end
value(0);
if i<=numel(t)||~seen,bad();end
    function bad()
        error('FastScope:LayoutJSON','Invalid or unrecognized FastScope layout JSON.');
    end
    function take(token)
        if i>numel(t)||~strcmp(t{i},token),bad();end
        i=i+1;
    end
    function value(depth)
        if depth>32 || i>numel(t),bad();end
        token=t{i};i=i+1;
        if strcmp(token,'{')
            if i<=numel(t)&&strcmp(t{i},'}'),i=i+1;return;end
            while true
                if i>numel(t)||t{i}(1)~='"',bad();end
                key=t{i};i=i+1;take(':');
                if depth==0&&strcmp(key,'"format"')
                    if seen,bad();end
                    take('"FastScopeLayout1"');seen=true;
                else,value(depth+1);end
                if i<=numel(t)&&strcmp(t{i},'}'),i=i+1;return;end
                take(',');
            end
        elseif strcmp(token,'[')
            if i<=numel(t)&&strcmp(t{i},']'),i=i+1;return;end
            while true
                value(depth+1);
                if i<=numel(t)&&strcmp(t{i},']'),i=i+1;return;end
                take(',');
            end
        elseif any(strcmp(token,{'}',']',',',':'})),bad();
        end
    end
end
