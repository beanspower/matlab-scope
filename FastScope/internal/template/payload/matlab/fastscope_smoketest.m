function dirs = fastscope_smoketest
% Run after fastscope_install on actual MATLAB/Simulink. Changes no user model.
% Two small captures remain available for manual viewer integration checks.
if exist('fastscope_capture','file')~=3,error('Run fastscope_install first.');end
[~,token]=fileparts(tempname);
mdl=['fscheck_' regexprep(token,'[^A-Za-z0-9_]','_')]; mdl=mdl(1:min(end,namelengthmax));
new_system(mdl); cleanup=onCleanup(@() close_system(mdl,0));
load_system('FastScope');
add_block('simulink/Sources/Clock',[mdl '/Time']);
add_block('simulink/Math Operations/Gain',[mdl '/Twice'],'Gain','2');
add_block('simulink/Signal Routing/Mux',[mdl '/Mux'],'Inputs','2');
add_block('simulink/Sources/Digital Clock',[mdl '/Slow'],'SampleTime','0.1');
add_block('simulink/Logic and Bit Operations/Relational Operator',[mdl '/Compare'],'Operator','>');
add_block('simulink/Sources/Constant',[mdl '/Threshold'],'Value','0.25');
add_block('FastScope/Scope',[mdl '/Scope']);
b=[mdl '/Scope'];
set_param(b,'fsPorts','3','fsNames','Vin,IL;slow;gate','fsLive','off');
add_line(mdl,'Time/1','Twice/1');
add_line(mdl,'Time/1','Mux/1');add_line(mdl,'Twice/1','Mux/2');
add_line(mdl,'Slow/1','Compare/1');add_line(mdl,'Threshold/1','Compare/2');
add_line(mdl,'Mux/1','Scope/1');add_line(mdl,'Slow/1','Scope/2');add_line(mdl,'Compare/1','Scope/3');
set_param(mdl,'StartTime','0','StopTime','1','SimulationMode','normal');
dirs=cell(1,2);
for k=1:2
    if k==1,set_param(mdl,'SolverType','Fixed-step','Solver','ode4','FixedStep','0.02');
    else,set_param(mdl,'SolverType','Variable-step','Solver','ode45','MaxStep','0.02');end
    sim(mdl);
    d=fastscope_last(b);dirs{k}=d;
    assert(~isempty(d)&&exist(fullfile(d,'done'),'file')==2,'Clean-close marker missing.');
    assert(~isempty(strfind(fileread(fullfile(d,'manifest.json')),'"Vin","IL"')),'Names missing.');
    A=readrows(d,0,3);B=readrows(d,1,2);C=readrows(d,2,2);
    assert(size(A,1)>=51&&abs(A(1,1))<1e-10&&abs(A(end,1)-1)<1e-10);
    assert(all(diff(A(:,1))>=0)&&max(abs(A(:,1)-A(:,2)))<1e-10&&max(abs(2*A(:,1)-A(:,3)))<1e-10);
    assert(size(B,1)==11&&max(abs(B(:,1)-(0:.1:1)'))<1e-10&&max(abs(B(:,1)-B(:,2)))<1e-10);
    assert(isequal(size(C),size(B))&&max(abs(C(:,1)-B(:,1)))<1e-10&&all(C(:,2)==double(B(:,2)>.25)));
end
assert(~strcmp(dirs{1},dirs{2}),'Independent runs must not overwrite one another.');
fprintf('PASS: Mux, independent rates, boolean gate, timestamps, values, completion, distinct run folders.\n');
fprintf('To inspect the second run: fastscope_open(''%s'')\n',dirs{2});
clear cleanup;
end
function a=readrows(d,g,n)
[f,msg]=fopen(fullfile(d,sprintf('group%d.bin',g)),'rb','ieee-le');if f<0,error('%s',msg);end
c=onCleanup(@()fclose(f));v=fread(f,inf,'double=>double');
assert(mod(numel(v),n)==0&&~isempty(v),'Bad group length.');a=reshape(v,n,[])';clear c;
end
