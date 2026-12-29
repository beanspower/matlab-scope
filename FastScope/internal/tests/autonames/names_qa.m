function names_qa
global DB; DB=containers.Map('KeyType','char','ValueType','any');
put('test/Scope','PortHandles',struct('Inport',1:7));
% Branch with label on parent, no label/handle on local segment.
input(1,101);put(101,'LineParent',201);wire(201,'Vds',501,601);
src(501,'Voltage Sensor','SubSystem',601);
% Unnamed 2-wide signal from second output of a source; numeric port name ignored.
input(2,102);wire(102,'',502,603);src(502,'Current Sensor','SubSystem',[602 603]);put(603,'Name','2');
% Mux with nested vector. Verify flattened order; parent's own generic name not used.
input(3,103);wire(103,'',503,604);mux(503,[11 12],[1 4]);
input(11,111);wire(111,'Vds',501,601);
input(12,112);wire(112,'',504,605);mux(504,[21 22 23],[1 2 1]);
input(21,121);wire(121,'',505,606);put(121,'SignalNameFromLabel','<Gate>');
input(22,122);wire(122,'',506,607);src(506,'Iabc','SubSystem',607);
input(23,123);wire(123,'',507,608);src(507,'From1','From',608);put(507,'GotoTag','PWM_ENABLE');
% No line source, but known upstream port via compiled connectivity (zero based).
input(4,-1);cp=repmat(struct('SrcBlock',-1,'SrcPort',-1),1,7);
cp(4).SrcBlock=502;cp(4).SrcPort=0;put('test/Scope','PortConnectivity',cp);put(602,'Name','Out1');
% Unknown splits for a 3-wide 2-input Mux must not invent child positions.
input(5,105);wire(105,'',508,609);mux(508,[31 32],[]);input(31,131);wire(131,'WRONG',501,601);
% InputSignalNames fallback and explicit last scalar.
input(6,-1);input(7,-1);put('test/Scope','InputSignalNames',{'','','','','','<FB>',''});
put('test/Scope','CompiledPortDataTypes',struct('Inport',{{'double','boolean','int16','single','double','double','boolean'}}));
times={[0 0],[0 0],[.1 0],[-1 0],[Inf 0],[],[]};
r=struct;for i=1:7,r.InputPort(i).SampleTime=times{i};end
put('test/Scope','RuntimeObject',r);put(6,'CompiledSampleTime',[.2 0]);
widths=[1 2 5 1 3 1 1];
[f1,before,g]=run(widths,'');
assert(isequal({g.dtype},{'double','boolean','int16','single','double','double','boolean'}));
assert(isequal({g.sampleKind},{'continuous','continuous','discrete','unknown','discrete','discrete','unknown'}));
assert(isequal({g.interpolation},{'linear','hold','hold','unknown','hold','hold','hold'}));
expect(g,1,{'Vds'});expect(g,2,{'Current Sensor:2[1]','Current Sensor:2[2]'});
expect(g,3,{'Vds [P3:1]','Gate','Iabc[1]','Iabc[2]','PWM_ENABLE'});
expect(g,4,{'Current Sensor:1'});expect(g,5,{'P5[1]','P5[2]','P5[3]'});expect(g,6,{'FB'});expect(g,7,{'P7'});
% A manual name is reserved even if an automatic port appears earlier.
[f2,~,g]=run(widths,';;i1,i2,i3,i4,i5;;;;Vds');expect(g,1,{'Vds [P1:1]'});
expect(g,3,{'i1','i2','i3','i4','i5'});expect(g,7,{'Vds'});assert(~strcmp(f1,f2));
% Explicit names are never rewritten; even manual duplicates stay as entered.
[~,~,g]=run(widths,'V;dup,dup;i1,i2,i3,i4,i5;q;a,b,c;z;V');expect(g,1,{'V'});expect(g,2,{'dup','dup'});expect(g,7,{'V'});
% Cyclic metadata/no source can never hang; an actual numeric *line label* is retained.
put(101,'LineParent',101);put(102,'Name','2');
[~,~,g]=run(widths,'');expect(g,1,{'P1'});expect(g,2,{'2[1]','2[2]'});
assert(isequal(fileread(f1),before),'prior run was changed');
disp('PASS: labels, branch/source names, mixed-width nested Mux, multi-out, From tag, manual override, duplicates, unavailable/looping metadata, old runs unchanged');
end
function [f,text,g]=run(widths,labels)
files=fastscope_prepare('test/Scope',widths,labels,false);
f=fullfile(fileparts(files{1}),'manifest.json');text=fileread(f);m=jsondecode(text);g=m.groups;
% jsondecode returns a cell array if only some groups contain optional
% displayNames/connected. Compare the stable raw fields in either format.
if iscell(g)
    raw=struct([]);
    for k=1:numel(g)
        for fld={'file','names','dtype','sampleKind','interpolation'}
            raw(k).(fld{1})=g{k}.(fld{1});
        end
    end
    g=raw;
end
assert(m.version==1);for k=1:numel(widths),assert(strcmp(g(k).file,sprintf('group%d.bin',k-1)));end
end
function expect(g,p,items)
assert(isequal(g(p).names(:)',items));
end
function mux(id,ports,widths)
put(id,'BlockType','Mux');put(id,'PortHandles',struct('Inport',ports));if ~isempty(widths),put(id,'CompiledPortWidths',struct('Inport',widths));end
end
function src(id,name,kind,outputs)
put(id,'Name',name);put(id,'BlockType',kind);put(id,'PortHandles',struct('Outport',outputs));
end
function input(h,line)
put(h,'Line',line);
end
function wire(h,name,src,op)
put(h,'Name',name);put(h,'SrcBlockHandle',src);put(h,'SrcPortHandle',op);
end
function put(h,k,v)
global DB;if isnumeric(h),h=sprintf('h%d',h);end
if isKey(DB,h),s=DB(h);else,s=struct();end
s.(k)=v;DB(h)=s;
end
