function fastscope_build_library
% Generate a native SLX in the MATLAB release where it will be used.
lib='FastScope'; here=fileparts(mfilename('fullpath')); dest=fullfile(here,[lib '.slx']);
if bdIsLoaded(lib)
    existing=get_param(lib,'FileName');
    if isempty(existing)||~strcmpi(existing,dest)||strcmp(get_param(lib,'Dirty'),'on')
        error('FastScope:LibraryBusy','An unrelated or modified FastScope diagram is open. Save/close it first.');end
    close_system(lib,0);
end
if exist(dest,'file') && ~strcmp(which([lib '.slx']),dest)
    error('FastScope:Shadow','Another FastScope.slx is earlier on the MATLAB path. Resolve before installation.');
end
new_system(lib,'Library'); closer=onCleanup(@()close_if_loaded(lib));
set_param(lib,'Lock','off');
block=[lib '/Scope'];
% Create the neutral built-in block first. Bind the MEX and its three
% bootstrap arguments together, before any mask variables are referenced.
add_block('built-in/S-Function',block,'Position',[70 65 190 135]);
set_param(block,'Parameters','1,char([]),0','FunctionName','fastscope_capture');
m=Simulink.Mask.create(block); m.Type='FastScope recording sink';
m.Description=['Real numeric/boolean signals or Mux vectors. One clock per input port. ' ...
    'Double-click to view; use Mask Parameters to edit. A recorded Mux expands at simulation start.'];
m.addParameter('Type','edit','Name','fsPorts','Prompt','Number of input ports (1..128)',...
    'Value','1','Evaluate','on','Tunable','off');
m.addParameter('Type','edit','Name','fsNames','Prompt','Channel names: comma = channel, semicolon = port (blank = automatic)',...
    'Value','','Evaluate','off','Tunable','off');
m.addParameter('Type','checkbox','Name','fsLive','Prompt','Open live viewer when simulation starts',...
    'Value','on','Evaluate','off','Tunable','off');
if ismethod(m,'addDialogControl')
    button=m.addDialogControl('pushbutton','fsReopen');
    button.Prompt='Open current / last recording';
    button.Callback='fastscope_open(gcb);';
end
% Self-contained normalized vector icon: recessed display, pedestal and trace.
% No bitmap, path, external font, or initialization callback.
icon=['plot([.13 .87 .87 .13 .13],[.27 .27 .88 .88 .27]);' ...
    'plot([.46 .46 .34 .66 .54 .54],[.27 .15 .15 .15 .15 .27]);' ...
    'color(''blue'');' ...
    'plot([.19 .33 .39 .46 .54 .62 .69 .81],[.53 .53 .66 .38 .73 .49 .55 .55]);'];
set_param(block,'Parameters','fsPorts,fsNames,fsLive','MaskIconUnits','normalized','MaskDisplay',icon);
% Required by Simulink for library-linked, variable-port masked S-functions.
% fsPorts is the evaluated mask workspace value; never re-evaluate user text.
set_param(block,'MaskSelfModifiable','on','MaskInitialization','fastscope_open(gcb,''configOnly'',fsPorts);');
set_param(block,'OpenFcn','fastscope_open(gcb);');
set_param(block,'PreSaveFcn','fastscope_layout(''save'',gcb);');
cb='fastscope_cohort(''reset'',gcb);';
set_param(block,'InitFcn',cb,'StopFcn',cb);
params=get_param(lib,'ObjectParameters');
if isfield(params,'EnableLBRepository'),set_param(lib,'EnableLBRepository','on');end
set_param(lib,'Lock','on');
if exist(dest,'file')
    [~,token]=fileparts(tempname(here));
    backup=fullfile(here,['FastScope_previous_' token '.slx.backup']);
    [ok,msg]=copyfile(dest,backup);if ~ok,error('FastScope:Backup','Could not back up existing library: %s',msg);end
    fprintf('Previous library backed up: %s\n',backup);
end
save_system(lib,dest); clear closer;
end
function close_if_loaded(sys)
if bdIsLoaded(sys),close_system(sys,0);end
end
