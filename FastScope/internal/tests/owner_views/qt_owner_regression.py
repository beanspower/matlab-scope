"""Offscreen GUI integration using actual owner reader, Qt signals, and subprocess pipes."""
import sys,os,subprocess,struct,time,tempfile,json
from pathlib import Path
root=Path(__file__).resolve().parents[2]
def wait(check):
    until=time.monotonic()+10
    while time.monotonic()<until:
        if check():return
        time.sleep(.03)
    raise AssertionError('timed out')
with tempfile.TemporaryDirectory(prefix='fs-owned-qt-') as temp:
    d=Path(temp);script=d/'probe.py';env=dict(os.environ,QT_QPA_PLATFORM='offscreen',PYTHONDONTWRITEBYTECODE='1')
    env['PYTHONPATH']=str(root/'template/payload/viewer')+os.pathsep+env.get('PYTHONPATH','')
    script.write_text("""import sys
from pathlib import Path
from fastscope import gui
folder=Path(sys.argv[1]);original=gui.ScopeWindow.show
def show(self):
    original(self)
    with (folder/'shows').open('a') as f:f.write('S')
    if not hasattr(self,'test_marker_timer'):
        self.test_marker_timer=gui.QtCore.QTimer(self)
        self.test_marker_timer.setInterval(50)
        self.test_marker_timer.timeout.connect(lambda:self.close() if (folder/'quit').exists() else None)
        self.test_marker_timer.start()
gui.ScopeWindow.show=show
raise SystemExit(gui.main(sys.argv[1:]))
""")
    items=[]
    try:
        for k in range(3):
            p=d/str(k);p.mkdir();(p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['gate']}]}));raw=struct.pack('<dddd',0.,0.,1.,1.);(p/'g.bin').write_bytes(raw)
            proc=subprocess.Popen([sys.executable,str(script),str(p)]+(['--owner-stdin'] if k<2 else []),env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            items.append((proc,p,raw))
        for proc,p,_ in items:wait(lambda:(p/'shows').exists())
        proc0,p0,_=items[0];proc0.stdin.write(b'SHOW\n');proc0.stdin.flush();wait(lambda:len((p0/'shows').read_text())>=2)
        proc0.stdin.close();assert proc0.wait(timeout=10)==0
        assert items[1][0].poll() is None and items[2][0].poll() is None
        # close stdin on the manually opened viewer: no owner flag, must ignore EOF.
        manual,pm,_=items[2];manual.stdin.close();time.sleep(.3);assert manual.poll() is None
        items[1][0].stdin.close();assert items[1][0].wait(timeout=10)==0
        (pm/'quit').touch();assert manual.wait(timeout=10)==0
        for proc,p,raw in items:assert (p/'g.bin').read_bytes()==raw
        print('PASS real Qt viewer: SHOW re-raised existing window; owning pipe EOF closed exact child; second model & manual viewer unaffected; manual ignores EOF; all retained files unchanged.')
    finally:
        for proc,p,_ in items:
            if proc.poll() is None:
                (p/'quit').touch()
                try:proc.wait(timeout=4)
                except subprocess.TimeoutExpired:proc.terminate();proc.wait(timeout=3)
