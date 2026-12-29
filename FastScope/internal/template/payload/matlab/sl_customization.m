function sl_customization(cm)
% Register ONE first-level entry. Legacy providers may be enumerated before
% a model exists, and cm_get_custom_schemas can call them with zero inputs.
if ~strcmpi(fileparts(which('fastscope_open')),fileparts(mfilename('fullpath'))),return;end
cm.addCustomMenuFcn('Simulink:ContextMenu',@items);trace('registered');
end
function list=items(varargin) %#ok<INUSD>
list={@action};trace('provider');
end
function s=action(varargin)
s=sl_action_schema;s.tag='FastScope:Parameters';
s.label='FastScope';s.state='Hidden';s.callback=@noop;
h=selected(varargin{:});if isempty(h),trace('schema: no single FastScope target');return;end
try
    % R2016a can run with a non-UTF-8 m-file locale; decode only once and
    % only for a real menu target. Never move this work into startup.
    persistent caption
    if isempty(caption),caption=['FastScope ' native2unicode(uint8([229 143 130 230 149 176 232 174 190 231 189 174 226 128 166]),'UTF-8')];end
    s.label=caption;
    obj=get_param(h,'Object');
    s.callback=@(varargin)showmask(h,obj,varargin{:});s.state='Enabled';trace('schema: enabled');
catch
    trace('schema: target closed');
end
end
function noop(varargin)
end
function showmask(b,obj,varargin)
try
    h=selected(varargin{:});
    if isequal(h,b)&&isequal(get_param(b,'Object'),obj),open_system(b,'mask');trace('opened');end
catch err
    trace(err.message);
end
end
function h=selected(varargin)
h=[];
try
    % Global menu provider: discard ordinary blocks before asking Simulink
    % for the selected objects in the entire current layer. gcbh alone is
    % NOT proof of selection; we still verify the exact single target below.
    active=gcbh;
    if isempty(active)||~isequal(get_param(active,'ReferenceBlock'),'FastScope/Scope'),return;end
    if ~strcmp(get_param(active,'MaskType'),'FastScope recording sink')|| ...
       ~strcmp(get_param(active,'FunctionName'),'fastscope_capture'),return;end
    sys=gcs;if isempty(sys),return;end
    % Some releases supply an editor/model context only at action time.
    % A known different model always takes precedence over stale gcs/gcbh.
    if ~isempty(varargin)&&~isempty(varargin{1})
        model=[];try info=varargin{1};model=info.model;catch,end
        if ~isempty(model)
            if ~isnumeric(model)&&~ischar(model),model=model.Handle;end
            if ~isequal(get_param(bdroot(sys),'Handle'),get_param(model,'Handle')),return;end
        end
    end
    items=find_system(sys,'SearchDepth',1,'FindAll','on','Selected','on');
    if isequal(items,active),h=active;return;end % common single-select fast path
    sysh=get_param(sys,'Handle');single=[];
    for i=1:numel(items)
        b=items(i);if b==sysh,continue;end
        k=get_param(b,'Type');
        if strcmp(k,'port'),continue;end % selected block may include its own port handles
        if ~strcmp(k,'block')||~isempty(single),return;end
        single=b;
    end
    if isequal(single,active),h=active;end
catch err
    trace(err.message);
end
end
function trace(msg)
% Optional diagnostic in Command Window only (off by default).
if strcmp(getenv('FASTSCOPE_MENU_TRACE'),'1'),fprintf('[FastScope menu] %s\n',msg);end
end
