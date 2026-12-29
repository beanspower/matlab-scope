function qa
global U P;P={};base=pwd;
old=fullfile(base,'old');new=fullfile(base,'new');empty=fullfile(base,'empty');safe=fullfile(base,'safe');ext=fullfile(base,'external');
f=fullfile(empty,'startup.m');U=empty;addpath(old,'-begin');assert(isempty(which('startup')));
try fastscope_register_release('payload-A','R2016a');error('expected failure');
catch e,assert(strcmp(e.identifier,'FastScope:Startup')&&~isempty(strfind(e.message,'variable')));fprintf('Old script: %s\n',e.message);end
assert(exist(f,'file')==0&&isempty(P));rmpath(old);clear fastscope_register_release;addpath(new,'-begin');addpath(empty,'-begin');
fastscope_register_release('payload-A','R2016a');assert(isequal(P,{'payload-A'}));
text=readbytes(f);assert(~isempty(strfind(char(text),'% FastScope managed startup v1')));assert(isempty(dir([f '.fastscope-*.bak'])));
rehash;assert(strcmp(which('startup'),f));fastscope_register_release('payload-B','R2016a');assert(isequal(P,{'payload-A','payload-B'}));
assert(isequal(readbytes(f),text)&&isempty(dir([f '.fastscope-*.bak'])));disp('PASS: new startup created/registered, repeat kept byte-identical, no spurious backup');
rmpath(empty);U=safe;f=fullfile(safe,'startup.m');
orig=uint8([239 187 191 37 32 228 184 173 13 10 97 61 49 59 13 10]);writebytes(f,orig);
addpath(safe,'-begin');rehash;assert(strcmp(which('startup'),f));
fastscope_register_release('payload-C','R2016a');assert(strcmp(P{end},'payload-C'));
backups=dir([f '.fastscope-*.bak']);assert(numel(backups)==1);assert(isequal(readbytes(fullfile(safe,backups(1).name)),orig));
out=readbytes(f); assert(isequal(out(1:3),orig(1:3)));assert(isequal(out(end-numel(orig)+4:end),orig(4:end)));
fastscope_register_release('payload-D','R2016a');assert(isequal(out,readbytes(f)));assert(numel(dir([f '.fastscope-*.bak']))==1);
disp('PASS: existing user startup preserved byte-for-byte including BOM/content; backup exact, repeat does not duplicate');
rmpath(safe);ef=fullfile(ext,'startup.m');writebytes(ef,uint8('site=1;'));addpath(ext,'-begin');rehash;U=fullfile(base,'declined');n=numel(P);
assert(strcmp(which('startup'),ef));deny('outside the MATLAB userpath');assert(~exist(fullfile(U,'startup.m'),'file')&&isequal(readbytes(ef),uint8('site=1;'))&&numel(P)==n);
disp('PASS: external active startup not hidden/changed; no preference written');rmpath(ext);
U=fullfile(base,'broken');f=fullfile(U,'startup.m');writebytes(f,uint8('function startup; disp(1); end'));addpath(U,'-begin');rehash;deny('function/class');assert(isempty(dir([f '.fastscope-*.bak'])));
tamper=uint8('% FastScope managed startup v1 BROKEN');writebytes(f,tamper);deny('was edited');assert(isequal(readbytes(f),tamper)&&numel(P)==n);rmpath(U);U='';deny('disabled');
disp('PASS: function startup/edited managed snippet/empty userpath remain explicit refusal cases');
end
function deny(fragment)
try fastscope_register_release('must-not-write','R2016a');error('no refusal');
catch e,assert(strcmp(e.identifier,'FastScope:Startup')&&~isempty(strfind(e.message,fragment)));end
end
function b=readbytes(path)
f=fopen(path,'rb');assert(f~=-1);b=fread(f,inf,'*uint8')';fclose(f);
end
function writebytes(path,b)
f=fopen(path,'wb');assert(f~=-1&&fwrite(f,b,'uint8')==numel(b));fclose(f);
end
