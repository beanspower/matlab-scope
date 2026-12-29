"""Shipped MATLAB launcher -> real Java stdin -> real offscreen Qt.
Only Simulink model metadata, applied mask trigger and timer are mocked."""
import ast,os,sys,tempfile,shutil,struct,subprocess,json
from pathlib import Path
root=Path(__file__).resolve().parents[2];mat=root/'template/payload/matlab';view=root/'template/payload/viewer'
with tempfile.TemporaryDirectory(prefix='fs-h14-') as td:
 d=Path(td);m=d/'matlab';v=d/'viewer';m.mkdir();v.mkdir()
 for name in ('fastscope_open','fastscope_last','fastscope_cohort'):shutil.copy(mat/(name+'.m'),m)
 old=(root/'tests/owner_views/owner_regression.py').read_text();part=old.split("(m/'timer.m').write_text(",1)[1].split('""")',1)[0]+'"""';(m/'timer.m').write_text(ast.literal_eval(part))
 (m/'bdroot.m').write_text("function r=bdroot(b),r='A';end")
 (m/'get_param.m').write_text("""function v=get_param(o,k),global N
if ischar(o),if strcmp(o,'A'),o=1;else,o=2;end;end
switch k
case 'FileName',v='A.slx';case 'Handle',v=o;case 'Object',v=20+o;
case 'BlockDiagramType',v='model';case 'SimulationStatus',v='stopped';
case 'fsPorts',v=num2str(N);
case {'InitFcn','StopFcn'},v='fastscope_cohort(''reset'',gcb);';
otherwise,error('mock:param','no property');end;end""")
 (v/'launch_fastscope.py').write_text("""from fastscope import gui
import sys,os
from pathlib import Path
show=gui.ScopeWindow.show
def start(w):
 show(w)
 if hasattr(w,'qa_timer'):return
 w.qa_timer=gui.QtCore.QTimer(w);w.qa_timer.setInterval(30)
 def check():
  node=w.config_node
  if node is None and not w.keys:return
  labels=[node.child(i).text(0).split()[0] for i in range(node.childCount() if node else 0)]
  n=w.configured_ports  # CONFIG is physical count, not connected signals.
  assert not any(x in ['P1','P2','P3','P4'] for x in labels),labels
  status='ready' if w.keys else ('waiting' if '等待' in w.stage else 'loading')
  Path(os.environ['H14_QA'],f'{n}_{len(w.keys)}_{status}_{os.getpid()}').touch()
 w.qa_timer.timeout.connect(check);w.qa_timer.start()
gui.ScopeWindow.show=start
raise SystemExit(gui.main(sys.argv[1:]))
""")
 q=d/'有数据';q.mkdir();(q/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'names':['current','voltage'],'file':'g.bin'}]}));(q/'g.bin').write_bytes(b''.join(struct.pack('<ddd',i,i%4,-i) for i in range(50)));(q/'done').touch()
 (d/'qa.m').write_text("""function qa
addpath(fullfile(pwd,'matlab'));global N;N=1;target='A/Scope';
% Installing or applying params must not open a process by itself.
fastscope_open(target,'configOnly',1);assert(isempty(getappdata(0,'FastScopeOwnedViews_H10')));
fastscope_open(target);pid=waitfor('1_0_waiting_*');
assert(isempty(fastscope_last(target))&&exist(fullfile(pwd,'manifest.json'),'file')==0);
N=4;fastscope_open(target,'configOnly',4);assert(strcmp(waitfor('4_0_waiting_*'),pid));
N=2;fastscope_open(target);assert(strcmp(waitfor('2_0_waiting_*'),pid));
record=fullfile(pwd,'有数据');fastscope_cohort('start',target,record);fastscope_last(target,record);
fastscope_open(target,'refreshOnly');assert(strcmp(waitfor('2_2_ready_*'),pid));
N=3;fastscope_open(target,'configOnly',3);assert(strcmp(waitfor('3_2_ready_*'),pid));
% No stale parameter edit should remove an actually recorded signal.
fastscope_open(target,'configOnly',300);assert(numel(getappdata(0,'FastScopeOwnedViews_H10'))==1);
disp('PASS empty model-owned preview 1->4->2, empty RecentRuns/no fake recording, same PID switches to real Unicode run and preserves two channels when preview changes to 3.');
end
function p=waitfor(pattern)
for i=1:600,x=dir(fullfile(pwd,pattern));if ~isempty(x),p=regexp(x(1).name,'[0-9]+$','match','once');return;end;pause(.025);end
error('qa:timeout','Missing %s',pattern);end
""")
 env=dict(os.environ,HOME=td,TMPDIR=td,H14_QA=td,QT_QPA_PLATFORM='offscreen',PYTHONDONTWRITEBYTECODE='1',FASTSCOPE_INTERNAL_SMOKE_DIR='')
 env['PYTHONPATH']=str(view)+os.pathsep+env.get('PYTHONPATH','')
 try:subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=td,env=env,check=True,timeout=60)
 except Exception:
  for f in d.glob('*.FastScopeViewer.log'): print(f.read_text(errors='replace')[-3500:],file=sys.stderr)
  raise
