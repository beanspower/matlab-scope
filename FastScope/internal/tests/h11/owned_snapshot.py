"""Offscreen real-Qt owned-window reopen while data grow, slow-disk test only.
Reads are slowed only in test child to make progress observable on a quick SSD.
Uses actual FastScope main, owner pipe, GUI timers, indexing and native key events.
"""
import json,os,subprocess,sys,tempfile,time,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def child(d,trace):
    from fastscope import gui,data
    from PySide6 import QtTest
    rows_orig=data._Group.rows
    def rows(g,*args,**kw):
        result=rows_orig(g,*args,**kw)
        if len(result)>10000:time.sleep(.065)
        return result
    data._Group.rows=rows
    original=gui.ScopeWindow.show
    def show(w):
        original(w)
        if hasattr(w,'qa_timer'):return
        w.qa_timer=gui.QtCore.QTimer(w);w.qa_timer.setInterval(24)
        def poll():
            if not w.isVisible():return
            overlay=w.overlay.isVisible();bar=w.overlay_bar;limit=w.bounds.get(str(d))
            state=[overlay,bar.minimum(),bar.maximum(),bar.value(),w.overlay_detail.text(),w.stage, w.follow.isChecked(),limit,w._xlim() if w.plots else None]
            with trace.open('a') as f:f.write(json.dumps(state)+'\n')
            for act in ('quit','fit','nav','follow'):
                cmd=trace.with_suffix('.'+act)
                if cmd.exists():
                    cmd.unlink()
                    if act=='quit':w.close()
                    elif act=='follow':w.follow.setChecked(True)
                    elif act=='fit':w.fit_all()
                    elif act=='nav':
                        w.follow.setChecked(True);w.plots[0].setXRange(1.,2.,padding=0);w.graphics.setFocus()
                        QtTest.QTest.keyClick(w.graphics,gui.Qt.Key.Key_Left)
                        trace.with_suffix('.navresult').write_text(json.dumps([w.follow.isChecked(),w._xlim()]))
        w.qa_timer.timeout.connect(poll);w.qa_timer.start()
    gui.ScopeWindow.show=show
    return gui.main([str(d),'--owner-stdin'])
def main():
    import numpy as np
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',PYTHONDONTWRITEBYTECODE='1')
    env['PYTHONPATH']=str(ROOT/'template/payload/viewer')+os.pathsep+env.get('PYTHONPATH','')
    with tempfile.TemporaryDirectory(prefix='fs-owned-reopen-') as temp:
        d=Path(temp);g=d/'g.bin';g.touch()
        def start(n):
            tr=d/('trace%d.txt'%n)
            proc=subprocess.Popen([sys.executable,__file__,'child',str(d),str(tr)],env=env,stdin=subprocess.PIPE)
            return proc,tr
        def states(tr):
            try:s=tr.read_text()
            except FileNotFoundError:return []
            ss=s.split('\n')[:-1];return [json.loads(x) for x in ss if x]
        def wait(test,timeout=20):
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                if test():return
                if proc.poll() is not None:raise AssertionError('child exited: %s'%proc.returncode)
                time.sleep(.025)
            raise AssertionError('timeout; '+str(states(tr)[-3:]))
        def add(n,offset):
            with g.open('ab') as f:
                for i in range(0,n,65536):
                    t=np.arange(offset+i,offset+min(n,i+65536),dtype='<f8')/100000.
                    np.column_stack((t,t%1,t%2)).astype('<f8').tofile(f)
        n=4000000;proc,tr=start(1)
        try:
            wait(lambda:any(x[0] and x[1:3]==[0,0] for x in states(tr)))
            (d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['a','b']}]}))
            wait(lambda:any('首批' in x[5] or '尚无样本' in x[5] for x in states(tr)))
            tr.with_suffix('.follow').touch()  # H14: explicitly request new rows.
            add(1000,0);wait(lambda:any(x[7] and x[7][1]>.009 for x in states(tr)))
            tr.with_suffix('.quit').touch();assert proc.wait(timeout=10)==0
            # Acquisition continues without a viewer; reopen exactly the same run.
            add(n-1000,1000)
            # Real model-owned reopen with an existing wide saved view. Tiny
            # live-tail views legitimately have too little index work for a %.
            (d/'layout.enabled').touch()
            (d/'layout.initial.json').write_text(json.dumps({'format':'FastScopeLayout1','mode':0,'span':50.,'follow':True,'records':[{}]}))
            # Explicitly persist the same 50 s overview in the H12 per-run layer;
            # otherwise the newest narrow viewport correctly takes precedence.
            (d/'fastscope.view.json').write_text(json.dumps({'format':'FastScopeRunView1','x':[-10.,40.],'follow':True,'unit':'s'}))
            proc,tr=start(2)
            wait(lambda:any(x[0] and x[2]==100 and 0<x[3]<100 for x in states(tr)))
            add(2048,n)
            wait(lambda:any(not x[0] and x[7] and x[7][1]>=((n+2047)/100000.) for x in states(tr)))
            s=states(tr);measured=[x[3] for x in s if x[0] and x[2]==100 and 0<x[3]<100]
            assert len(set(measured))>=2 and all(0<=i<=100 for i in measured),measured
            tr.with_suffix('.nav').touch();wait(lambda:tr.with_suffix('.navresult').is_file())
            follow,xrange=json.loads(tr.with_suffix('.navresult').read_text());assert not follow and xrange[0]<1 and abs(xrange[1]-xrange[0]-1)<1e-5,(follow,xrange)
            proc.stdin.close();assert proc.wait(timeout=10)==0 and g.stat().st_size==(n+2048)*24
            print('PASS: empty/unknown; closed owned viewer; reopened same %.2f MB raw growing capture; responsive real-Qt progress observed %s; live tail advanced; native Left pans without widening, detaches follow; owner EOF exits clean.'%(n*24/1e6,sorted(set(measured))))
        finally:
            if proc.poll() is None:
                proc.stdin.close();proc.wait(timeout=10)
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='child':raise SystemExit(child(Path(sys.argv[2]),Path(sys.argv[3])))
    main()
