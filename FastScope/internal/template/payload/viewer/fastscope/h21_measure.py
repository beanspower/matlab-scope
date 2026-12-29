"""H21 independent measurement-channel selections, cursor overlay and worker progress."""
from __future__ import annotations
import math
import threading
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

Qt=C.Qt
KINDS=('x','stats')

def identities(w):
    """The owner slot survives a new run. Independent comparisons remain tied to their recordings.
    The true wire identity (not an editable alias or the current row index) guards rewires.
    """
    ids={}
    for p in w.paths:
        primary=w.owned and p==w.preview.primary
        rec='@owner' if primary else p
        slots=(w.wire_slots if primary else w.record_slots).get(p,{})
        for (port,element,label),raw in slots.items():ids[p,raw]=(rec,port,element,label,raw)
    return ids

def selected(w,kind):
    choice=w.measure_choices[kind]
    if choice is None:return tuple(k for _,k,_ in w.visible())
    ids=identities(w)
    return tuple(k for k in w.keys if ids.get(k) in choice)

def export_choices(w,model):
    result={}
    for kind,choice in w.measure_choices.items():
        if choice is not None:
            result[kind]=[list(x) for x in sorted(choice) if not model or x[0] in ('@owner',w.model_primary)]
    return result

def import_choices(w,obj):
    choices=dict.fromkeys(KINDS)
    if isinstance(obj,dict):
        for kind in KINDS:
            vals=obj.get(kind)
            if not isinstance(vals,list):continue
            choices[kind]={tuple(v) for v in vals if isinstance(v,list) and len(v)==5
                           and all(isinstance(v[i],str) for i in (0,3,4))
                           and all(type(v[i]) is int and v[i]>0 for i in (1,2))}
    w.measure_choices=choices

def choose(w,kind):
    d=W.QDialog(w.stats_dialog if kind=='stats' and w.stats_dialog else w)
    d.setWindowTitle(('区间统计' if kind=='stats' else 'X 游标读数')+' · 信号选择')
    d.resize(410,420);lay=W.QVBoxLayout(d)
    lay.addWidget(W.QLabel('勾选要读取的信号；不影响波形显隐。'))
    tree=W.QListWidget();lay.addWidget(tree)
    ids=identities(w);on=set(selected(w,kind))
    for i,k in enumerate(w.keys):
        it=W.QListWidgetItem(w.alias[k[0]]+' · '+w.table.item(i,0).text(),tree)
        it.setFlags(it.flags()|Qt.ItemFlag.ItemIsUserCheckable);it.setData(Qt.ItemDataRole.UserRole,ids[k])
        it.setCheckState(Qt.CheckState.Checked if k in on else Qt.CheckState.Unchecked)
    row=W.QHBoxLayout();lay.addLayout(row)
    def toggle(value):
        for i in range(tree.count()):tree.item(i).setCheckState(value)
    for title,value in [('全选',Qt.CheckState.Checked),('清空',Qt.CheckState.Unchecked)]:
        b=W.QPushButton(title);row.addWidget(b);b.clicked.connect(lambda _,v=value:toggle(v))
    bb=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel)
    lay.addWidget(bb);bb.accepted.connect(d.accept);bb.rejected.connect(d.reject)
    if d.exec()!=W.QDialog.DialogCode.Accepted:return
    w.measure_choices[kind]={tuple(tree.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(tree.count()) if tree.item(i).checkState()==Qt.CheckState.Checked}
    if kind=='x':w.points.setRowCount(0);w.request_cursor_read()
    else:w.stats_table.setRowCount(0);w.schedule_stats(final=True)
    w.commit_layout()

class Meter:
    """Lock-protected mailbox, never a Qt object or per-row event queue."""
    def __init__(self):self.lock=threading.Lock();self.last=(0,0)
    def set(self,done,fraction):
        with self.lock:self.last=(done,max(0.,min(1.,fraction)))
    def get(self):
        with self.lock:return self.last

def progress_ui(w):
    bar=w.stats_bar
    if not w.stats_dialog.isVisible() or not w.cursors.isChecked():
        bar.hide();return
    if w.stats_dirty and (w.stats_future is None or w.stats_stop.is_set()):
        bar.setRange(0,0);bar.setFormat('等待最新区间…');bar.show();return
    if w.stats_future is None:bar.hide();return
    done,frac=w.stats_meter.get();n=len(w.stats_key[0])
    if n:
        pct=min(99,int(100*(done+frac)/n))
        bar.setRange(0,100);bar.setValue(pct);bar.setFormat(f'已完成 {done}/{n} 个通道 · {pct}%');bar.show()
    else:bar.hide()

def format_si(value,unit):
    if not math.isfinite(value):return '—'
    if unit=='s':
        options=((1,'s'),(1e-3,'ms'),(1e-6,'µs'),(1e-9,'ns'),(1e-12,'ps'))
    else:options=((1e9,'GHz'),(1e6,'MHz'),(1e3,'kHz'),(1,'Hz'))
    scale,name=next(((s,n) for s,n in options if abs(value)>=s),options[-1]) if value else (1,unit)
    return f'{value/scale:.6g} {name}'

def note_drop(w):
    obj=w.x_note
    if obj is not None:
        obj.hide();scene=obj.scene()
        obj.setParentItem(None)
        if scene is not None:scene.removeItem(obj)
    w.x_note=None;w.x_note_vb=None;w.x_note_anchor=None;w.x_note_stamp=None

def note_at(w,vb,scene):
    if not w.cursors.isChecked():return
    if vb is not w.x_note_vb:
        note_drop(w)
        # Parent to the ViewBox itself, not its data-transform child. Dimensions
        # are in scene pixels; no extra auto-ranging participant or mouse target.
        note=W.QGraphicsRectItem(vb);note.setZValue(1e7);note.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        note.setPen(G.QPen(G.QColor('#e6b8eb')));note.setBrush(G.QColor(24,33,43,225))
        label=W.QGraphicsSimpleTextItem(note);label.setBrush(G.QColor('#fff5ff'));label.setPos(5,2)
        label.setAcceptedMouseButtons(Qt.MouseButton.NoButton);note.label=label
        w.x_note=note;w.x_note_vb=vb
    w.x_note_anchor=vb.mapFromScene(scene);note_update(w)

def note_update(w):
    if w.x_note is None or w.x_note_anchor is None:return
    if not w.cursors.isChecked():w.x_note.hide();return
    vb=w.x_note_vb;note=w.x_note;anchor=w.x_note_anchor
    rect=C.QRectF(0,0,vb.width(),vb.height())
    views=vb.scene().views() if vb.scene() else []
    if views:
        view=views[0];vp=view.viewport();vr=vp.visibleRegion().boundingRect()
        if not vr.isEmpty():rect=rect.intersected(vb.mapRectFromScene(view.mapToScene(vr).boundingRect()))
    dt=w.cursor[1]-w.cursor[0];stamp=(dt,anchor.x(),anchor.y(),rect.x(),rect.y(),rect.width(),rect.height())
    if stamp==w.x_note_stamp:return
    w.x_note_stamp=stamp
    hz=format_si(1./abs(dt),'Hz') if dt and math.isfinite(dt) else '—'
    note.label.setText(f'Δt = {format_si(dt,"s")}    f = {hz}')
    size=note.label.boundingRect();ww=size.width()+10;hh=size.height()+4
    if ww>rect.width(): # Small subplots use two lines instead of clipping frequency.
        note.label.setText(f'Δt = {format_si(dt,"s")}\nf = {hz}');size=note.label.boundingRect();ww=size.width()+10;hh=size.height()+4
    if not rect.isValid() or ww>rect.width() or hh>rect.height():note.hide();return
    note.setRect(0,0,ww,hh)
    note.setPos(max(rect.left(),min(anchor.x()+10,rect.right()-ww)),max(rect.top(),min(anchor.y()+10,rect.bottom()-hh)));note.show()

def note_default(w):
    if w.cursors.isChecked() and w.plots and w.x_note is None:
        vb=w.plots[0].getViewBox()
        note_at(w,vb,vb.mapToScene(C.QPointF(vb.width()*.38,vb.height()*.08)))
