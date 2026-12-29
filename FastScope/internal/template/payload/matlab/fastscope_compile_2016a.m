function used = fastscope_compile_2016a(here,outdir)
if nargin<2,outdir=here;end
% One-shot MEX compile. Never call mex -setup, setx, configuremingw, or savepath.
if ~strcmpi(version('-release'),'2016a') || ~strcmp(computer('arch'),'win64')
    error('FastScope:Release','This installer targets only Windows x64 MATLAB R2016a.');
end
tdm=getenv('FASTSCOPE_TDM_ROOT');
mwold=getenv('MW_MINGW64_LOC');pathold=getenv('PATH');
guard=onCleanup(@()restore_environment(mwold,pathold));
if ~isempty(tdm)
    if any(isspace(tdm))
        error('FastScope:CompilerPath','R2016a MinGW requires a path without spaces; the installer could not supply a short alias: %s.',tdm);
    end
    gcc=fullfile(tdm,'bin','gcc.exe');
    if exist(gcc,'file')~=2,error('FastScope:CompilerFiles','Missing bundled compiler: %s',gcc);end
    ver=probe(gcc,'-dumpversion');machine=probe(gcc,'-dumpmachine');brand=probe(gcc,'--version');
    if ~strcmp(ver,'4.9.2') || ~strcmpi(machine,'x86_64-w64-mingw32') || isempty(strfind(lower(brand),'tdm'))
        error('FastScope:CompilerIdentity','Expected TDM-GCC 4.9.2 x86_64-w64-mingw32; got %s, %s, %s.',ver,machine,brand);end
    xml=fullfile(matlabroot,'bin','win64','mexopts','mingw64.xml');
    if exist(xml,'file')~=2
        error('FastScope:CompilerXML','The built-in R2016a MinGW C options file is missing: %s. Repair MATLAB, then retry.',xml);end
    setenv('MW_MINGW64_LOC',tdm);
    opts={'-f',xml};used=['TDM-GCC ' ver ' (' machine ') from ' tdm];
else
    % Available only when batch installer could not supply its bundled compiler.
    % Still force -f so MATLAB does not create/change a default compiler choice.
    cc=mex.getCompilerConfigurations('C','Selected');
    if isempty(cc),cc=mex.getCompilerConfigurations('C','Installed');end
    if isempty(cc)
        error('FastScope:Compiler','Portable compiler missing and no MATLAB-supported C compiler was detected by R2016a. No default compiler or PATH was changed.');end
    used=['existing supported compiler: ' cc(1).Name];opts={'-f',cc(1).MexOpt};
end
fprintf('FastScope one-shot build via %s\n',used);
clear fastscope_capture;
mex(opts{:},['-I' fullfile(matlabroot,'simulink','include')],'-outdir',outdir,fullfile(here,'fastscope_capture.c'),'-lfixedpoint');
clear guard
end
function text=probe(exe,option)
% No system shell. All arguments are literal, no quoting of user paths.
cmd=javaObject('java.util.ArrayList');
cmd.add(javaObject('java.lang.String',exe));cmd.add(javaObject('java.lang.String',option));
b=javaObject('java.lang.ProcessBuilder',cmd);b.redirectErrorStream(true);p=b.start();
stream=javaObject('java.io.InputStreamReader',p.getInputStream());reader=javaObject('java.io.BufferedReader',stream);
close=onCleanup(@()reader.close());text='';
while true
    s=reader.readLine();if isempty(s),break;end
    text=[text char(s) sprintf('\n')]; %#ok<AGROW>
end
code=p.waitFor();text=strtrim(text);clear close
if code~=0,error('FastScope:CompilerProbe','Compiler probe %s failed (%d): %s',option,code,text);end
end
function restore_environment(mw,p)
setenv('MW_MINGW64_LOC',mw);setenv('PATH',p);
end
