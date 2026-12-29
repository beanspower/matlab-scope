function path = fastscope_last(block,value)
% Remember up to 128 model/block -> recording folder pointers, never samples.
persistent sessions latest
if isempty(sessions), sessions=containers.Map('KeyType','char','ValueType','char'); end
if nargin<1,block='';end
key=block;
if ~isempty(block)
    try
        modelFile=get_param(bdroot(block),'FileName');
        if ~isempty(modelFile),key=[modelFile char(10) block];end
    catch
        % A block removed since capture is still accessible via the run folder.
    end
end
if nargin==2
    sessions(key)=value; latest=value; path=value;
    if ~isempty(getenv('FASTSCOPE_INTERNAL_SMOKE_DIR')),return;end
    try
        list=getpref('FastScope','RecentRuns',cell(0,2));
        if ~iscell(list)||size(list,2)~=2,list=cell(0,2);end
        list(strcmp(list(:,1),key),:)=[];
        list=[{key,value};list];list=list(1:min(128,size(list,1)),:);
        setpref('FastScope','RecentRuns',list);
    catch err
        warning('FastScope:Recent','Cannot save recent-run pointer: %s. Raw recording is unaffected.',err.message);
    end
    return
end
if isempty(key)&&~isempty(latest),path=latest;return;end
if ~isempty(key)&&isKey(sessions,key),path=sessions(key);return;end
list=getpref('FastScope','RecentRuns',cell(0,2));path='';
if iscell(list)&&size(list,2)==2&&~isempty(list)
    if isempty(key),path=list{1,2};
    else,i=find(strcmp(list(:,1),key),1);if ~isempty(i),path=list{i,2};end;end
end
end
