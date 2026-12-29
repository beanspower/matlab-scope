function ok=fastscope_smoketest_fixedpoint
% Disposable R2016a real fixed-point acceptance; standard smoke always runs.
ok=false;
if isempty(ver('fixedpoint'))||~license('test','Fixed_Point_Toolbox')
    fprintf('SKIP: Fixed-Point Designer not available; standard capture tests still required.\n');return
end
% A license may exist but all seats be in use. Do not turn an unavailable
% optional product into installation failure. Actual simulation failures
% after successful checkout are never swallowed.
if ~license('checkout','Fixed_Point_Toolbox')
    fprintf('SKIP: Fixed-Point Designer checkout unavailable.\n');return
end
[~,token]=fileparts(tempname);mdl=['fsfxp_' regexprep(token,'[^A-Za-z0-9_]','_')];mdl=mdl(1:min(end,namelengthmax));
new_system(mdl);cleanup=onCleanup(@()close_system(mdl,0));
load_system('FastScope');
add_block('simulink/Sources/Digital Clock',[mdl '/Time'],'SampleTime','0.25');
add_block('simulink/Sources/Constant',[mdl '/Half'],'Value','0.5');
add_block('simulink/Logic and Bit Operations/Relational Operator',[mdl '/Compare'],'Operator','>=');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Gate'],'OutDataTypeStr','fixdt(0,1,0)');
add_block('simulink/Signal Routing/Mux',[mdl '/GateMux'],'Inputs','2');
add_block('simulink/Math Operations/Bias',[mdl '/Center'],'Bias','-0.5');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Signed'],'OutDataTypeStr','fixdt(1,12,3)');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Scaled'],'OutDataTypeStr','fixdt(1,12,0.125,-0.5)');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Wide64'],'OutDataTypeStr','fixdt(1,64,4)');
add_block('simulink/Signal Attributes/Data Type Conversion',[mdl '/Wide128'],'OutDataTypeStr','fixdt(0,128,4)');
add_block('FastScope/Scope',[mdl '/Scope']);
b=[mdl '/Scope'];set_param(b,'fsPorts','5','fsNames','gateA,gateB;signed;scaled;wide64;wide128','fsLive','off');
add_line(mdl,'Time/1','Compare/1');add_line(mdl,'Half/1','Compare/2');
add_line(mdl,'Compare/1','Gate/1');add_line(mdl,'Gate/1','GateMux/1');add_line(mdl,'Gate/1','GateMux/2');
add_line(mdl,'GateMux/1','Scope/1');add_line(mdl,'Time/1','Center/1');
add_line(mdl,'Center/1','Signed/1');add_line(mdl,'Signed/1','Scope/2');
add_line(mdl,'Center/1','Scaled/1');add_line(mdl,'Scaled/1','Scope/3');
add_line(mdl,'Center/1','Wide64/1');add_line(mdl,'Wide64/1','Scope/4');
add_line(mdl,'Time/1','Wide128/1');add_line(mdl,'Wide128/1','Scope/5');
set_param(mdl,'StartTime','0','StopTime','1','SimulationMode','normal','SolverType','Fixed-step','Solver','ode4','FixedStep','0.25');
sim(mdl);d=fastscope_last(b);
assert(exist(fullfile(d,'done'),'file')==2,'Fixed-point recording incomplete.');
a=readrows(d,0,3);s=readrows(d,1,2);c=readrows(d,2,2);w64=readrows(d,3,2);w128=readrows(d,4,2);
assert(size(a,1)==5&&size(s,1)==5&&size(c,1)==5);
assert(all(a(:,2)==double(a(:,1)>=0.5))&&isequal(a(:,2),a(:,3)));
assert(max(abs(s(:,2)-(s(:,1)-0.5)))<1e-12&&max(abs(c(:,2)-(c(:,1)-0.5)))<1e-12);
manifest=fileread(fullfile(d,'manifest.json'));
assert(~isempty(strfind(manifest,'"dtype":"boolean"'))&&~isempty(strfind(manifest,'"dtype":"fixed-point"')));
assert(isequal(w64,s)&&isequal(w128,[s(:,1),s(:,1)]));
assert(~isempty(strfind(manifest,'"precision":"binary64-rounded"')));
% Simulink's documented data type override produces ScaledDouble values.
% Exercise the same model with real-world (not stored-integer) capture.
set_param(mdl,'DataTypeOverride','ScaledDoubles');sim(mdl);d=fastscope_last(b);
assert(exist(fullfile(d,'done'),'file')==2,'ScaledDouble recording incomplete.');
s2=readrows(d,1,2);c2=readrows(d,2,2);
assert(isequal(s2,s)&&isequal(c2,c));
manifest=fileread(fullfile(d,'manifest.json'));assert(~isempty(strfind(manifest,'"dtype":"scaled-double"')));
ok=true;fprintf('PASS: fixed-point ufix1 Mux, signed/bias-scaled, 64/128-bit values and ScaledDouble override.\n');clear cleanup;
end
function a=readrows(d,g,n)
[f,msg]=fopen(fullfile(d,sprintf('group%d.bin',g)),'rb','ieee-le');if f<0,error('%s',msg);end
c=onCleanup(@()fclose(f));v=fread(f,inf,'double=>double');
assert(mod(numel(v),n)==0&&~isempty(v));a=reshape(v,n,[])';clear c;
end
