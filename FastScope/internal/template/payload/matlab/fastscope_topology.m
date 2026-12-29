function hint=fastscope_topology(action,block,folder,identity,uid)
% Session-only provenance: no model handles, graph IDs or paths persisted in
% archived JSON. Attest only exact same loaded owning model and block object,
% exact run folder and unchanged physical source graph (including Mux order).
hint='';key='FastScopeCaptureTopology_H19';
try
    h=get_param(block,'Handle');b=get_param(h,'Object');
    r=get_param(bdroot(block),'Object');
    if isempty(b)||isempty(r),return;end
    list=getappdata(0,key);if isempty(list),list={};end
    index=[];
    for k=1:numel(list)
        if isequal(list{k}.handle,h)&&isequal(list{k}.block,b)&&isequal(list{k}.root,r),index=k;break;end
    end
    if strcmp(action,'bind')
        entry=struct('handle',h,'block',b,'root',r,'folder',folder,'uid',uid,'signature',{identity});
        if ~isempty(index),list(index)=[];end
        list=[{entry},list];setappdata(0,key,list(1:min(end,128)));return
    end
    if isempty(index),return;end
    rec=list{index};if ~strcmp(rec.folder,folder),return;end
    flags=repmat({'false'},1,numel(identity));
    for j=1:min(numel(identity),numel(rec.signature))
        if ~isempty(identity{j})&&~isempty(rec.signature{j})&&isequal(identity{j},rec.signature{j}),flags{j}='true';end
    end
    hint=[',"capture":{"run_id":"' rec.uid '","unchanged":[' strjoin(flags,',') ']}'];
catch
    % Unknown ownership/graph is not evidence of unchanged wiring.
end
end
