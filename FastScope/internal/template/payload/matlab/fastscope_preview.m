function [out,labels,singleLeaf,identity]=fastscope_preview(block,n,specs,widths)
% Static preview of physical wiring ONLY. No compilation, evaluation, data
% reads or assumptions that a leaf carries one scalar. Normalize to bounded
% Unicode JSON (R2016a predates jsonencode). Payload is transported as hex.
p=readprop(block,'PortHandles',struct());ports=cell(1,n);labels=cell(1,n);singleLeaf=false(1,n);identity=cell(1,n);
if nargin<4,widths=[];end
% Simulation-start callers pass the same validated per-port specs as the
% recorder. Before simulation, use only the text saved in this block's mask.
if nargin<3
    raw=readprop(block,'fsNames','');specs=repmat({''},1,n);
    if ischar(raw)&&~isempty(strtrim(raw))
        parts=regexp(raw,';','split');
        if numel(parts)==n,specs=parts;end % don't shift malformed port groups
    end
end
budget=1024; countLeft=8192-n; bytesLeft=58*1024; % bounded even for cyclic/branch-heavy models
for i=1:n
    fallback=sprintf('%s (P%d)',native2unicode(uint8([230 156 170 229 145 189 229 144 141 228 191 161 229 143 183]),'UTF-8'),i);rows={};
    if isfield(p,'Inport')&&i<=numel(p.Inport)
        w=[];if numel(widths)==n,w=widths(i);end
        [rows,singleLeaf(i),sig]=trace(block,i,p.Inport(i),fallback,[],0,w);
        if ~isempty(sig),identity{i}={sig,specs{i}};end
        if ~isempty(rows)&&~isempty(strtrim(specs{i}))
            % Count from the configured names is provisional until mdlStart
            % checks the real compiled width. Disconnected ports stay empty.
            parts=cellfun(@caption,regexp(specs{i},',','split'),'UniformOutput',false);
            if numel(parts)<=8192
                auto=rows;
                for j=1:numel(parts)
                    if isempty(parts{j})
                        if numel(auto)==numel(parts),parts{j}=auto{j};
                        else,parts{j}=fallback;end
                    end
                end
                rows=parts;
            end
        end
    end
    labels{i}=rows;
    q=cellfun(@quote,rows,'UniformOutput',false);part=['[' strjoin(q,',') ']'];
    nb=numel(unicode2native(part,'UTF-8'));
    if ~isempty(rows)&&(nb>bytesLeft||numel(rows)>countLeft+1)
        part=['["' fallback '"]']; % one connected group, never invent a width
    else
        bytesLeft=bytesLeft-nb;countLeft=countLeft-max(0,numel(rows)-1);
    end
    ports{i}=part;
end
out=['{"ports":[' strjoin(ports,',') ']}'];
    function [rows,leaf,sig]=trace(dest,idx,ph,fallback,seen,depth,w)
        rows={};leaf=false;sig={};budget=budget-1;
        line=readprop(ph,'Line',-1); src=-1;op=-1;label='';derived='';visited=[];explicit={};
        while valid(line)&&numel(visited)<32&&~any(visited==line)
            visited(end+1)=line; %#ok<AGROW>
            rawLabel=readprop(line,'Name',[]);if ischar(rawLabel)&&~isempty(rawLabel),explicit{end+1}=rawLabel;end %#ok<AGROW>
            if isempty(label),label=clean(rawLabel);end
            if isempty(derived),derived=clean(readprop(line,'SignalNameFromLabel',''));end
            if ~valid(src),src=readprop(line,'SrcBlockHandle',-1);end
            if ~valid(op),op=readprop(line,'SrcPortHandle',-1);end
            line=readprop(line,'LineParent',-1);
        end
        if ~valid(src)&&valid(op)
            parent=readprop(op,'Parent','');if ~isempty(parent),src=readprop(parent,'Handle',-1);end
        end
        % Branch endpoints in older Simulink may lack the root line's source.
        % Input PortConnectivity entries reference a block and zero-based
        % output index. Never use the block's display Name as a signal name.
        if ~valid(src)||~valid(op)
            pc=readprop(dest,'PortConnectivity',[]);
            if isstruct(pc)&&idx<=numel(pc)&&isfield(pc,'SrcBlock')&&valid(pc(idx).SrcBlock)
                if ~valid(src),src=pc(idx).SrcBlock;end
                if ~valid(op)&&isequal(src,pc(idx).SrcBlock)&&isfield(pc,'SrcPort')
                    hp=readprop(src,'PortHandles',struct());k=pc(idx).SrcPort;
                    if isnumeric(k)&&isscalar(k)&&isfinite(k)&&k>=0&&k==fix(k)&&isfield(hp,'Outport')&&k<numel(hp.Outport)
                        op=hp.Outport(k+1);
                    end
                end
            end
        end
        if ~valid(src)&&~valid(op),return;end % dangling wire, no upstream input
        if isempty(derived)&&valid(op),derived=clean(readprop(op,'SignalNameFromLabel',''));end
        if isempty(label),label=derived;end
        if isempty(label)
            in=readprop(dest,'InputSignalNames',{});
            if iscell(in)&&numel(in)>=idx,label=clean(in{idx});end
        end
        % Some R2016a sources (HDL co-simulation and subsystem ports)
        % export the actual signal as port.Name, not as a graphical line label.
        % Match the compiled resolver without mistaking generic port numbers or
        % arbitrary source block display names for wire labels.
        if isempty(label)&&valid(op)
            candidate=clean(readprop(op,'Name',''));
            if isempty(regexpi(candidate,'^(\d+|out(port)?\s*\d*|port\s*\d+)$','once')),label=candidate;end
        end
        if isempty(label)&&valid(src)&&strcmp(readprop(src,'BlockType',''),'From')
            label=clean(readprop(src,'GotoTag','')); % explicit signal route
        end
        if isempty(label),rows={fallback};else,rows={label};end
        % Exact owner/source endpoint + explicit labels only: exclude compiled
        % propagated labels (may disappear after stop), widths, dirty state.
        obj=[];if valid(src),obj=readprop(src,'Object',[]);end
        if valid(src)&&valid(op)&&~isempty(obj)
            sig={obj,src,op,explicit,readprop(src,'GotoTag',''),readprop(op,'Name','')};
        end
        if budget<0||depth>=16,sig={};return;end
        if ~valid(src)||any(seen==src),sig={};return;end
        kind=readprop(src,'BlockType','');hp=readprop(src,'PortHandles',struct());
        leaf=~isempty(kind)&&~strcmp(kind,'Mux');
        if strcmp(kind,'Mux')
            if ~isfield(hp,'Inport')||isempty(hp.Inport)||numel(hp.Inport)>budget,sig={};return;end
            count=numel(hp.Inport);cw=[];
            if ~isempty(w)
                cp=readprop(src,'CompiledPortWidths',struct());if isstruct(cp)&&isfield(cp,'Inport'),cw=cp.Inport;end
                if ~validwidths(cw,count,w)
                    cw=zeros(1,count);
                    for j=1:count
                        v=readprop(hp.Inport(j),'CompiledPortWidth',[]);if isnumeric(v)&&isscalar(v),cw(j)=v;end
                    end
                end
                if ~validwidths(cw,count,w)
                    if count==w,cw=ones(1,count);elseif count==1,cw=w;else,cw=[];end
                end
            end
            children={};ids=cell(1,count);
            for k=1:count
                v=[];if ~isempty(cw),v=cw(k);end
                [child,~,ids{k}]=trace(src,k,hp.Inport(k),fallback,[seen src],depth+1,v);
                children=[children child]; %#ok<AGROW>
            end
            if isempty(sig)||any(cellfun('isempty',ids)),sig={};else,sig{end+1}=ids;end
            if ~isempty(w)&&isempty(cw)
                % Cannot map children to compiled vector elements; top label
                % (if genuine) may safely describe the whole vector.
                leaf=true;rows=expand(rows{1},w);return
            end
            if ~isempty(children)
                missing=strcmp(children,fallback)|strncmp(children,[fallback '['],numel(fallback)+1);
                if ~isempty(label)&&all(missing)
                    % Only the aggregate name is known, not child widths.
                    rows={label};leaf=true; % may be indexed at known compiled width
                else
                    if ~isempty(label)&&isempty(w),children(missing)={label};end
                    rows=children;
                end
            end
        end
        if ~isempty(w)&&numel(rows)==1&&w>1,rows=expand(rows{1},w);end
    end
end
function ok=validwidths(v,n,w)
ok=isnumeric(v)&&isvector(v)&&numel(v)==n&&all(isfinite(v))&&all(v>=1)&&all(v==floor(v))&&sum(v)==w;
end
function out=expand(base,w)
if w==1,out={base};else,out=arrayfun(@(i)sprintf('%s[%d]',base,i),1:w,'UniformOutput',false);end
end
function s=caption(s)
% Single-line UI label only; canonical recording IDs are not normalized.
% Preserve literal angle brackets, quotes, slashes and Unicode in user aliases.
s=strtrim(regexprep(s,'[\x00-\x1f\x7f]',' '));
if numel(s)>1024,s=s(1:1024);if double(s(end))>=55296&&double(s(end))<=56319,s(end)=[];end;end
end
function q=quote(v)
q=['"' strrep(strrep(v,'\','\\'),'"','\"') '"'];
end
function s=clean(s)
if ~ischar(s)||size(s,1)~=1,s='';return;end
s=strtrim(regexprep(s,'[\x00-\x1f\x7f]',' '));
if any(strcmp(s,{'<>','<','>'})),s='';return;end
if numel(s)>2&&s(1)=='<'&&s(end)=='>',s=strtrim(s(2:end-1));end
if numel(s)>180,s=s(1:180);if double(s(end))>=55296&&double(s(end))<=56319,s(end)=[];end;end
end
function v=readprop(h,k,d)
try v=get_param(h,k);catch,v=d;end
end
function ok=valid(h)
ok=isnumeric(h)&&isscalar(h)&&isfinite(h)&&h>0;
end
