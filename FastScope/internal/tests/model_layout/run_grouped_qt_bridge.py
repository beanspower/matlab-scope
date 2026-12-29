"""Independent H9: actual Qt viewer -> actual MATLAB bridge (mock Simulink) -> fresh viewer.
Usage: python run_grouped_qt_bridge.py /path/to/octave-cli. No real SLX/Matlab claim.
"""
import json,os,shutil,struct,subprocess,sys,tempfile,time
from pathlib import Path
here=Path(__file__).resolve().parent;root=here.parents[1]
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(root/'template/payload/viewer'))
from PySide6 import QtCore as C,QtWidgets as W
from fastscope.gui import ScopeWindow
app=W.QApplication.instance() or W.QApplication([])
def wait_for(fn,seconds=12):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        app.processEvents()
        if fn():return
        time.sleep(.008)
    raise AssertionError('timed out')
def make_run(folder):
    folder.mkdir();(folder/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':['Vds','iL','PWM']}]}))
    (folder/'g.bin').write_bytes(b''.join(struct.pack('<4d',t/100,t,2*t,t%2) for t in range(101)))
    (folder/'done').touch()
def load(folder):
    w=ScopeWindow([folder],auto_follow=False);w.show()
    wait_for(lambda:len(w.keys)==3 and len(w.plots)>0);return w
with tempfile.TemporaryDirectory(prefix='scope-H9-') as t:
    d=Path(t);r1=d/'run1';r2=d/'run2';make_run(r1);make_run(r2);(r1/'layout.enabled').touch()
    w=load(r1);style={'color':'#2566ab','width':3,'mode':'linear','marker':'圆点','pen':'虚线'};w.styles[w.keys[0]]=style.copy()
    w.table.item(2,0).setText('驱动');w.table.item(2,0).setCheckState(C.Qt.CheckState.Unchecked)
    w.tree.clearSelection()
    for k in w.keys[:2]:w.tree.items[k].setSelected(True)
    assert len(w.tree.selectedItems())==2
    w.tree.group_selected(True);w.schedule_layout();w.flush_layout()
    groups=w.layout_data(model=True)['records'][0]
    assert w.mode.currentIndex()==2 and len(w.plots)==1 and w.plots_by_key[w.keys[0]] is w.plots_by_key[w.keys[1]]
    assert groups['Vds'][1]==groups['iL'][1] and groups['PWM'][0] is False
    cfg=json.loads((r1/'layout.current.json').read_text());assert cfg['styles'][0]['Vds']==style
    w.close();w.graphics.clear();w.deleteLater();app.sendPostedEvents(None,C.QEvent.Type.DeferredDelete);app.processEvents()
    for name in ['get_param','set_param','bdroot']:
        shutil.copy(here/(name+'.m.fixture'),d/(name+'.m'))
    shutil.copy(root/'template/payload/matlab/fastscope_layout.m',d)
    # Simulate a new block instance from saved UserData, with double invocations
    # of genuine bridge and a byte comparison outside Octave.
    (d/'qa.m').write_text("""function qa
global U P M O N;U={struct('other',17)};P={'on'};M='model';O=[1];N=0;
delete('run1/layout.enabled');fastscope_layout('init','B1','run1');fastscope_layout('save','B1');assert(N==1 && U{1}.other==17);
clear fastscope_layout;O=[2];fastscope_layout('init','B1','run2');end
""")
    subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=d,check=True,env=dict(os.environ,HOME=t,FASTSCOPE_INTERNAL_SMOKE_DIR=''))
    assert (r2/'layout.initial.json').read_bytes()==(r1/'layout.current.json').read_bytes()
    w=load(r2);assert w.mode.currentIndex()==2 and len(w.plots)==1
    assert w.layout_data(model=True)['records'][0]==groups and w.styles[w.keys[0]]==style
    w.tree.clearSelection()
    for k in w.keys[:2]:w.tree.items[k].setSelected(True)
    w.tree.group_selected(False);assert len(w.plots)==2 and w.plots_by_key[w.keys[0]] is not w.plots_by_key[w.keys[1]]
    assert w.table.item(2,0).text()=='驱动' and not w.table.item(2,0).checkState()==C.Qt.CheckState.Checked
    # Emit the same range-commit signals as explicit mouse gestures. Only the
    # requested axes/pane move offscreen cursors. In-range cursors stay exact.
    w.timer.stop();w.cursors.setChecked(True);w.y_cursors.setChecked(True)
    p0,p1=w.plots;v0=p0.getViewBox();v1=p1.getViewBox()
    p0.setXRange(10,20,padding=0);p0.setYRange(100,200,padding=0);p1.setYRange(0,1,padding=0)
    w.cursor=[11.,-99.];w.cursor_busy=True
    for pair in w.lines:
        for i,h in enumerate(pair):h.setValue(w.cursor[i])
    w.cursor_busy=False
    yp={plot:lines for plot,lines in w.y_pairs.values()};yp[p0][0].setValue(150);yp[p0][1].setValue(300);yp[p1][0].setValue(-7)
    v0.rangeCommitted.emit(True,False)
    assert w.cursor[0]==11 and 10<w.cursor[1]<20 and yp[p0][1].value()==300
    v0.rangeCommitted.emit(False,True)
    assert yp[p0][0].value()==150 and 100<yp[p0][1].value()<200 and yp[p1][0].value()==-7
    w.arm_zoom(0);assert all(plot.getViewBox().zoom_mode==0 for plot in w.plots)
    w.rebuild();assert w.zoom_mode==0 and all(plot.getViewBox().zoom_mode==0 for plot in w.plots)
    w.close();w.graphics.clear();w.deleteLater();app.sendPostedEvents(None,C.QEvent.Type.DeferredDelete);app.processEvents()
    print('PASS H9: Qt multiselection/merge -> grouped JSON -> UTF-8 UserData with unrelated field -> next run in fresh window -> matching group, alias, visibility, custom style -> split; axis-local in/out-of-range cursor handling and persistent zoom tool.')
