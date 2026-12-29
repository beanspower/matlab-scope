"""H12 view controls; archived recordings are copied by a background worker."""
import json,math,os,tempfile,sys
from pathlib import Path
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
Qt=C.Qt
UNITS={'auto':1.,'s':1.,'ms':1e-3,'µs':1e-6,'ns':1e-9}
STATE='fastscope.view.json'
def limits(values):
    try:
        a,b=map(float,values)
        if all(math.isfinite(x) for x in (a,b,b-a)) and a<b:return [a,b]
    except (TypeError,ValueError,OverflowError):pass
    return None

def app_icon():
    icon=G.QIcon()
    for n in (16,24,32,48,64,128,256):
        pm=G.QPixmap(n,n);pm.fill(Qt.GlobalColor.transparent);p=G.QPainter(pm);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.scale(n/64,n/64);p.setPen(Qt.PenStyle.NoPen);p.setBrush(G.QColor('#16324c'));p.drawRoundedRect(C.QRectF(1,1,62,62),12,12)
        p.setPen(G.QPen(G.QColor('#416987'),1))
        for z in (16,32,48):p.drawLine(6,z,58,z);p.drawLine(z,7,z,56)
        p.setPen(G.QPen(G.QColor('#5bf6c3'),4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(G.QPolygonF([C.QPointF(x,y) for x,y in ((7,42),(19,42),(25,14),(31,50),(38,26),(43,37),(56,37))]));p.end();icon.addPixmap(pm)
    return icon

def fft_dialog(w):
    if not w.keys:return None
    d=W.QDialog(w);d.setWindowTitle('FFT · 单边幅值谱');f=W.QFormLayout(d)
    src=W.QComboBox();src.setObjectName('fft_source');src.addItems([w.label(k) for k in w.keys]);src.setCurrentIndex(max(0,w.table.currentRow()));f.addRow('源通道',src)
    mode=W.QComboBox();mode.addItems(['当前可见时间','X 游标 A/B','自定义']);mode.model().item(1).setEnabled(w.cursors.isChecked());mode.setCurrentIndex(int(w.cursors.isChecked()));f.addRow('分析区间',mode)
    lo=W.QLineEdit();hi=W.QLineEdit();f.addRow('起始（s）',lo);f.addRow('终止（s）',hi)
    def sync():
        if mode.currentIndex()!=2:
            a,b=sorted(w.cursor if mode.currentIndex()==1 else w._xlim());lo.setText(str(a));hi.setText(str(b))
        lo.setEnabled(mode.currentIndex()==2);hi.setEnabled(mode.currentIndex()==2)
    sync();mode.currentIndexChanged.connect(sync)
    win=W.QComboBox();win.addItems(['Hann','Hamming','矩形','Blackman']);f.addRow('窗函数',win);dc=W.QCheckBox('去除直流分量');dc.setChecked(True);f.addRow(dc)
    f.addRow(W.QLabel('频率：Hz；单边峰值幅度：与信号同单位（非 dB / RMS）。\n原始样本 4～100 万点；非等间距将线性重采样。'))
    err=W.QLabel();f.addRow(err);bb=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel);f.addRow(bb)
    bb.rejected.connect(d.reject);bb.accepted.connect(lambda:d.accept() if limits([lo.text(),hi.text()]) else err.setText('起止必须有限，终止须大于起始。'))
    if d.exec()!=W.QDialog.DialogCode.Accepted:return None
    a,b=limits([lo.text(),hi.text()]);return w.keys[src.currentIndex()],a,b,{'window':('hann','hamming','rectangular','blackman')[win.currentIndex()],'remove_dc':dc.isChecked()}

def apply_units(p,unit):
    ax=p.getAxis('bottom');ax.enableAutoSIPrefix(unit=='auto');ax.setScale(1/UNITS[unit])
    p.setLabel('bottom','时间',units='s' if unit=='auto' else unit)

def set_y(w,p,c):
    ax=p.getAxis('left');ax.precision=c['precision'];ax.picture=None;ax.update()
    if c['auto']:p.getViewBox().enableAutoRange(axis=p.getViewBox().YAxis,enable=True)
    else:p.setYRange(*c['range'],padding=0)
def valid_y(c):
    if not isinstance(c,dict) or not isinstance(c.get('auto'),bool) or type(c.get('precision')) is not int or not 0<=c['precision']<=9:return None
    yy=limits(c.get('range'))
    if yy:return {'auto':c['auto'],'precision':c['precision'],'range':yy}
def sync_axes(w):
    for p in w.plots:
        apply_units(p,w.x_unit);keys=[k for k,q in w.plots_by_key.items() if q is p]
        conf=next((w.axis_y[k] for k in keys if k in w.axis_y),None)
        if conf:set_y(w,p,conf)
def axis_dialog(w,p,x):
    if p not in w.plots:return
    d=W.QDialog(w);d.setWindowTitle('X 轴属性 · 时间' if x else 'Y 轴属性 · 当前子图');f=W.QFormLayout(d);r=p.viewRange()[0 if x else 1]
    lo=W.QLineEdit();hi=W.QLineEdit();u=W.QComboBox();u.addItems(list(UNITS));u.setCurrentText(w.x_unit)
    factor=UNITS[w.x_unit] if x else 1.
    lo.setText(str(r[0]/factor));hi.setText(str(r[1]/factor))
    def convert(unit):
        nonlocal factor
        new=UNITS[unit]
        try:
            a,b=float(lo.text())*factor,float(hi.text())*factor;lo.setText(str(a/new));hi.setText(str(b/new))
        except ValueError:pass
        factor=new
    if x:f.addRow('单位（auto 输入秒）',u);u.currentTextChanged.connect(convert)
    auto=W.QCheckBox('自动幅度范围');pr=W.QSpinBox();pr.setRange(0,9);pr.setValue(getattr(p.getAxis('left'),'precision',3))
    if not x:
        auto.setChecked(bool(p.getViewBox().autoRangeEnabled()[1]));f.addRow(auto);f.addRow('刻度最多小数位',pr)
        lo.setDisabled(auto.isChecked());hi.setDisabled(auto.isChecked());auto.toggled.connect(lo.setDisabled);auto.toggled.connect(hi.setDisabled)
    f.addRow('起始' if x else '最小值',lo);f.addRow('终止' if x else '最大值',hi)
    err=W.QLabel();f.addRow(err);bb=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel);f.addRow(bb);bb.rejected.connect(d.reject)
    def chosen():
        if not x and auto.isChecked():return limits(r)
        try:return limits([float(lo.text())*factor,float(hi.text())*factor])
        except ValueError:return None
    bb.accepted.connect(lambda:d.accept() if chosen() else err.setText('请输入有限范围；最大值必须大于最小值。'))
    if d.exec()!=W.QDialog.DialogCode.Accepted:return
    value=chosen()
    if x:
        w.manual();w.x_unit=u.currentText();w.explicit_x=value
        for plot in w.plots:apply_units(plot,w.x_unit)
        w.plots[0].setXRange(*value,padding=0);w.rehome(True,[])
    else:
        conf={'auto':auto.isChecked(),'range':value,'precision':pr.value()}
        for k,plot in w.plots_by_key.items():
            if plot is p:w.axis_y[k]=conf
        set_y(w,p,conf);w.align_axes();w.rehome(False,[p])
    w.schedule_layout()
def archive_dialog(w):
    paths=[p for p in w.paths if p not in w.derived_paths]
    if not paths:return
    p=paths[0]
    if len(paths)>1:
        names=[w.alias[k]+' · '+k for k in paths];row=w.table.currentRow();active=w.keys[row][0] if row>=0 else p
        name,ok=W.QInputDialog.getItem(w,'完整录波另存为','选择记录',names,paths.index(active) if active in paths else 0,False)
        if not ok:return
        p=paths[names.index(name)]
    if not (Path(p)/'done').is_file():
        w.info.setPlainText('这次录波尚未正常结束；停止仿真后再另存完整记录。');return
    name,_=W.QFileDialog.getSaveFileName(w,'完整录波另存为 · 输入新文件夹名称',str(Path(p).with_name(Path(p).name+'_保存')),'录波目录 (*)',options=W.QFileDialog.Option.DontConfirmOverwrite)
    if not name:return
    w.save_view();w.flush_layout();w.queue.append(('archive',(p,name)));w.info.setPlainText('正在复制完整录波…')

def read_state(p):
    if not p.is_file() or p.is_symlink() or p.stat().st_size>65536:return None
    d=json.loads(p.read_text(encoding='utf-8'));return d if isinstance(d,dict) and d.get('format')=='FastScopeRunView1' else None
def store(w):
    if not w.view_ready or w.view_suspended or len(w.paths)!=1 or w.opening or not w.plots or w.first_frame:return
    path=Path(next(iter(w.paths)))/STATE;xx=limits(w._xlim())
    if not xx:return
    tmp=None
    try:
        if path.is_symlink() or (path.exists() and read_state(path) is None):return
        d={'format':'FastScopeRunView1','x':xx,'follow':w.follow.isChecked(),'unit':w.x_unit}
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,prefix='.view-',delete=False) as f:
            tmp=Path(f.name);json.dump(d,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    except (ValueError,TypeError,OSError) as exc:w.statusBar().showMessage('本次视窗状态未保存：'+str(exc))
    finally:
        if tmp:tmp.unlink(missing_ok=True)
def restore(w,p):
    if len(w.paths)!=1 or w.opening:return
    try:s=read_state(Path(p)/STATE)
    except (ValueError,TypeError,OSError):return
    if not s or type(s.get('follow')) is not bool or not limits(s.get('x')) or not w.plots:return
    x=limits(s['x']);w.x_unit=s.get('unit') if isinstance(s.get('unit'),str) and s.get('unit') in UNITS else w.x_unit
    for plot in w.plots:apply_units(plot,w.x_unit)
    w.plots[0].setXRange(*x,padding=0);w.applying_layout=True
    try:w.span.setValue(x[1]-x[0]);w.follow.setChecked(s['follow'])
    finally:w.applying_layout=False
    w.fit_pending=False;w.invalidate()

def route(w,obj,e):
    et=e.type()
    held=getattr(w,'_pressed_pan',None)
    if held and ((et==C.QEvent.Type.MouseButtonRelease and e.button()==Qt.MouseButton.LeftButton) or
                 (et in (C.QEvent.Type.UngrabMouse,C.QEvent.Type.Hide,C.QEvent.Type.WindowDeactivate) and obj in held[1:])):
        try:held[0].end_hand()
        except RuntimeError:pass  # plot was replaced by a new recording
        w._pressed_pan=None
    if et not in (C.QEvent.Type.MouseButtonDblClick,C.QEvent.Type.MouseButtonPress,C.QEvent.Type.MouseButtonRelease,C.QEvent.Type.MouseMove,C.QEvent.Type.Wheel):return False
    if not isinstance(obj,W.QWidget):return False
    if w.cursor_drag and et in (C.QEvent.Type.MouseMove,C.QEvent.Type.MouseButtonRelease):
        vp,v,line,ix,delta=w.cursor_drag
        if obj is not vp:return False
        view=vp.parentWidget();pt=v.mapSceneToView(view.mapToScene(e.position().toPoint()))
        if et==C.QEvent.Type.MouseButtonRelease and e.button()!=Qt.MouseButton.LeftButton:return False
        line.setValue((pt.x() if ix==0 else pt.y())+delta)
        if ix==0:
            from .h21_measure import note_at
            note_at(w,v,view.mapToScene(e.position().toPoint()))
        if et==C.QEvent.Type.MouseButtonRelease:
            w.cursor_drag=None;line.sigPositionChangeFinished.emit(line)
        e.accept();return True
    if et==C.QEvent.Type.MouseMove or et==C.QEvent.Type.MouseButtonRelease:return False
    views=[w.graphics]+[f.widget for f in w.windows]+w.result_windows
    view=next((v for v in views if obj is v.viewport()),None)
    if view is None:return False
    if et==C.QEvent.Type.Wheel:
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.AltModifier):return False
        if view is w.graphics:
            sb=w.scroll.verticalScrollBar();dy=e.pixelDelta().y() or e.angleDelta().y()/120*max(20,sb.singleStep()*3)
            sb.setValue(round(sb.value()-dy))
        e.accept();return True
    if e.button()!=Qt.MouseButton.LeftButton:return False
    scene=view.mapToScene(e.position().toPoint())
    for i,p in enumerate(w.plots):
        if p.scene() is not view.scene():continue
        if et==C.QEvent.Type.MouseButtonDblClick:
            for side in ('bottom','left'):
                ax=p.getAxis(side)
                if ax.mapRectToScene(ax.rect()).contains(scene):
                    axis_dialog(w,p,side=='bottom');e.accept();return True
            continue
        vb=p.getViewBox()
        if not vb.sceneBoundingRect().contains(scene):continue
        vpos=vb.mapSceneToView(scene);hits=[]
        for axis,pair in ((0,w.lines[i]),(1,next((pair for plot,pair in w.y_pairs.values() if plot is p),[]))):
            for line in pair:
                if not line.isVisible():continue
                v=line.value();s=vb.mapViewToScene(C.QPointF(v,vpos.y()) if axis==0 else C.QPointF(vpos.x(),v))
                dist=abs((s.x()-scene.x()) if axis==0 else (s.y()-scene.y()))
                if dist<=8:hits.append((dist,axis,line,v-(vpos.x() if axis==0 else vpos.y())))
        if hits:
            _,axis,line,delta=min(hits,key=lambda a:a[0]);w.cursor_drag=(obj,vb,line,axis,delta);w.last_plot=p;view.setFocus()
            if axis==0:
                from .h21_measure import note_at
                note_at(w,vb,scene)
            e.accept();return True
        if et==C.QEvent.Type.MouseButtonPress and (not p.legend or not p.legend.sceneBoundingRect().contains(scene)):
            # The Qt drag threshold is useful for panning, not for feedback.
            vb._pan_vp=obj;vb.setCursor(Qt.CursorShape.ClosedHandCursor);obj.setCursor(Qt.CursorShape.ClosedHandCursor)
            w._pressed_pan=(vb,obj,view.window())
            return False
    return False
