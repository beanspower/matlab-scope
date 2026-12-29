function fastscope_register_release(here,release)
% Install one release-dispatching bootstrap. Keep old startup bytes and backup.
paths=regexp(userpath,pathsep,'split');paths=paths(~cellfun('isempty',paths));
if isempty(paths),error('FastScope:Startup','MATLAB userpath is disabled. No startup file was modified.');end
folder=paths{1};if exist(folder,'dir')~=7,[ok,msg]=mkdir(folder);if ~ok,error('%s',msg);end;end
startupFile=fullfile(folder,'startup.m');active=which('startup');
if ~isempty(active)
    activeDir=fileparts(active);
    if ~any(strcmpi(activeDir,paths)) || ~strcmpi(active,fullfile(activeDir,'startup.m'))
        error('FastScope:Startup',['Active startup is outside the MATLAB userpath or not editable M-code: %s. ' ...
            'Not replacing or shadowing user/site startup.'],active);end
    startupFile=active;folder=activeDir;
end
tag='% FastScope managed startup v1';
lines={tag, ...
    'try', ...
    '    if ispref(''FastScope'', [''InstallDir_R'' version(''-release'')])', ...
    '        addpath(getpref(''FastScope'', [''InstallDir_R'' version(''-release'')]), ''-begin'');', ...
    '    end', ...
    'catch fastscope_startup_exception', ...
    '    warning(''FastScope:Startup'', ''%s'', fastscope_startup_exception.message);', ...
    '    clear fastscope_startup_exception', ...
    'end', ...
    '% End FastScope managed startup', ''};
snippet=uint8(strjoin(lines,sprintf('\r\n')));old=uint8([]);backup='';
if exist(startupFile,'file')==2
    fid=fopen(startupFile,'rb');if fid<0,error('FastScope:Startup','Cannot read %s.',startupFile);end
    old=fread(fid,inf,'*uint8')';fclose(fid);
end
pref=['InstallDir_' release];
if ~isempty(strfind(char(old),tag))
    if isempty(strfind(char(old),char(snippet))) && isempty(strfind(char(old),strrep(char(snippet),sprintf('\r\n'),sprintf('\n'))))
        error('FastScope:Startup','Managed startup section was edited. Refusing to overwrite it.');end
    setpref('FastScope',pref,here);return;
end
if any(old==0),error('FastScope:Startup','Binary/UTF-16 startup.m detected. No edits made.');end
bom=uint8([]);body=old;
if numel(body)>=3 && isequal(body(1:3),uint8([239 187 191])),bom=body(1:3);body=body(4:end);end
% Conservative safeguard: a user's startup function needs insertion inside its
% body, not before its declaration. Avoid parsing/reformatting arbitrary code.
if ~isempty(regexp(char(body),'(?m)^\s*(function|classdef)(\s|$)','once'))
    error('FastScope:Startup','Startup contains function/class definitions. Left unchanged to avoid altering its semantics.');end
temp=[tempname(folder) '.tmp'];cleanup=onCleanup(@()cleanfile(temp));
[fid,msg]=fopen(temp,'wb');if fid<0,error('FastScope:Startup','Cannot create bootstrap: %s',msg);end
data=[bom snippet body];n=fwrite(fid,data,'uint8');r=fclose(fid);
if n~=numel(data)||r~=0,error('FastScope:Startup','Startup write incomplete; original unchanged.');end
if exist(startupFile,'file')==2
    [~,suffix]=fileparts(tempname(folder));backup=[startupFile '.fastscope-' suffix '.bak'];
    [ok,msg]=copyfile(startupFile,backup);if ~ok,error('FastScope:Backup','Could not back up startup: %s',msg);end
    fprintf('FastScope startup backup: %s\n',backup);
end
[ok,msg]=movefile(temp,startupFile,'f');if ~ok,error('FastScope:Startup','Could not install bootstrap: %s. Backup: %s',msg,backup);end
setpref('FastScope',pref,here);clear cleanup;
end
function cleanfile(f)
if exist(f,'file')==2,delete(f);end
end
