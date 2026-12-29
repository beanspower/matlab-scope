function fastscope_install
% One-time setup. Requires a supported C compiler (mex -setup C).
here=fileparts(mfilename('fullpath'));
addpath(here);
if ~license('test','Simulink'),error('FastScope:License','MATLAB + Simulink are required; PLECS is not.');end
fprintf('Compiling FastScope for %s (%s) ...\n',computer,mexext);
if mislocked('fastscope_capture'), error('FastScope:Busy','Stop all simulations before recompiling.'); end
clear fastscope_capture
mex(['-I' fullfile(matlabroot,'simulink','include')],'-outdir',here,fullfile(here,'fastscope_capture.c'),'-lfixedpoint');
fastscope_build_library;
if savepath~=0
    warning('FastScope:Path','Path is active this session; addpath(''%s'') in startup.m for future sessions.',here);
end
fprintf('FastScope installed. Run fastscope_smoketest to validate, then open_system(''FastScope'').\n');
end
