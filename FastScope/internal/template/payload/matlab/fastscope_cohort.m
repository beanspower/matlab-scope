function token=fastscope_cohort(action,block,folder)
% Process-local membership only; never read a session token from a recording.
token='';name='FastScopeCohorts_H13';
try
    r=bdroot(block);h=get_param(r,'Handle');obj=get_param(h,'Object');key=sprintf('%.17g',h);
    if ~strcmp(get_param(r,'BlockDiagramType'),'model'),return;end
    m=getappdata(0,name);if isempty(m),m=containers.Map('KeyType','char','ValueType','any');end
    if isKey(m,key),c=m(key);else,c=[];end
    if isempty(c)||~isequal(c.obj,obj),c=struct('obj',obj,'active','','runs',containers.Map('KeyType','char','ValueType','any'));end
    if strcmp(action,'parent')||strcmp(action,'setparent')
        % A parent belongs to this exact active diagram generation AND root.
        if ~iscell(folder)||numel(folder)<2||isempty(c.active)||~strcmp(c.active,folder{1}),return;end
        if ~isfield(c,'parents'),return;end
        if strcmp(action,'parent')
            if isKey(c.parents,folder{2}),token=c.parents(folder{2});end
            return
        end
        c.parents(folder{2})=folder{3};
    elseif strcmp(action,'reset')
        c.active='';
    else
        b=get_param(block,'Handle');bk=sprintf('%.17g',b);bo=get_param(b,'Object');
        prior=[];if isKey(c.runs,bk),prior=c.runs(bk);end
        if strcmp(action,'get')
            if ~isempty(prior)&&strcmp(folder,prior.folder)&&isequal(bo,prior.obj),token=prior.token;end
            return
        end
        if strcmp(action,'bind')
            if ~isempty(prior)&&isempty(prior.folder)&&isequal(bo,prior.obj)&&strcmp(prior.token,c.active)
                prior.folder=folder;c.runs(bk)=prior;m(key)=c;setappdata(0,name,m);token=prior.token;
            end
            return
        end
        if ~strcmp(action,'start'),return;end
        cb='fastscope_cohort(''reset'',gcb);';
        if ~strcmp(get_param(block,'InitFcn'),cb)||~strcmp(get_param(block,'StopFcn'),cb),return;end
        if isempty(c.active)||(~isempty(prior)&&strcmp(c.active,prior.token))
            c.parents=containers.Map('KeyType','char','ValueType','char');
            uid=javaMethod('randomUUID','java.util.UUID');c.active=strrep(char(uid.toString()),'-','');
        end
        token=c.active;c.runs(bk)=struct('folder',folder,'obj',bo,'token',token);
    end
    m(key)=c;setappdata(0,name,m);
catch
    token=''; % Missing or unresolved generation: no linking, never guess.
end
end
