function fastscope_smoketest_numeric
% Mandatory ordinary R2016a SDK acceptance: fixed-shape matrix/N-D and
% floating-point complex values, no separate toolbox license required.
[~,token]=fileparts(tempname);mdl=['fsnum_' regexprep(token,'[^A-Za-z0-9_]','_')];mdl=mdl(1:min(end,namelengthmax));
new_system(mdl);cleanup=onCleanup(@()close_system(mdl,0));
load_system('FastScope');
add_block('simulink/Sources/Digital Clock',[mdl '/Time'],'SampleTime','0.25');
add_block('simulink/Signal Routing/Mux',[mdl '/Mux'],'Inputs','4');
add_line(mdl,'Time/1','Mux/1');
for k=2:4
    g=sprintf('Gain%d',k);
    add_block('simulink/Math Operations/Gain',[mdl '/' g],'Gain',num2str(k));
    add_line(mdl,'Time/1',[g '/1']);add_line(mdl,[g '/1'],sprintf('Mux/%d',k));
end
add_block('simulink/Math Operations/Gain',[mdl '/Negative'],'Gain','-2');add_line(mdl,'Time/1','Negative/1');
add_block('simulink/Math Operations/Reshape',[mdl '/Matrix'],'OutputDimensionality','Customize','OutputDimensions','[2 2]');
add_line(mdl,'Mux/1','Matrix/1');
add_block('simulink/Math Operations/Reshape',[mdl '/ND'],'OutputDimensionality','Customize','OutputDimensions','[2 1 2]');
add_line(mdl,'Mux/1','ND/1');
add_block('simulink/Math Operations/Real-Imag to Complex',[mdl '/Z']);
add_line(mdl,'Mux/1','Z/1');add_line(mdl,'Negative/1','Z/2');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Single'],'OutDataTypeStr','single');
add_line(mdl,'Z/1','Single/1');
b=[mdl '/Scope'];add_block('FastScope/Scope',b);
set_param(b,'fsPorts','4','fsNames','m1,m2,m3,m4;n1,n2,n3,n4;z1,z2,z3,z4;s1,s2,s3,s4','fsLive','off');
add_line(mdl,'Matrix/1','Scope/1');add_line(mdl,'ND/1','Scope/2');
add_line(mdl,'Z/1','Scope/3');add_line(mdl,'Single/1','Scope/4');
set_param(mdl,'StartTime','0','StopTime','1','SimulationMode','normal','SolverType','Fixed-step','Solver','ode4','FixedStep','0.25');
sim(mdl);d=fastscope_last(b);assert(exist(fullfile(d,'done'),'file')==2,'Numeric recording incomplete.');
a=readrows(d,0,5);n=readrows(d,1,5);z=readrows(d,2,9);s=readrows(d,3,9);
t=(0:.25:1)';v=t*(1:4);expected=zeros(5,8);expected(:,1:2:end)=v;expected(:,2:2:end)=repmat(-2*t,1,4);
assert(isequal(a,[t v])&&isequal(n,[t v])&&isequal(z,[t expected])&&isequal(s,[t expected]));
m=fileread(fullfile(d,'manifest.json'));
assert(~isempty(strfind(m,'"shape":[2,2]'))&&~isempty(strfind(m,'"shape":[2,1,2]'))&&~isempty(strfind(m,'"complex":true'))&&~isempty(strfind(m,'"z1.Re","z1.Im","z2.Re","z2.Im"')));
fprintf('PASS: matrix and N-D column-major order, complex double/single Re/Im values, shape metadata.\n');clear cleanup;
end
function a=readrows(d,g,n)
[f,msg]=fopen(fullfile(d,sprintf('group%d.bin',g)),'rb','ieee-le');if f<0,error('%s',msg);end
c=onCleanup(@()fclose(f));v=fread(f,inf,'double=>double');assert(mod(numel(v),n)==0&&~isempty(v));a=reshape(v,n,[])';clear c;
end
