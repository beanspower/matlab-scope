"""FastScope desktop viewer. All Run access is serialized off the Qt thread."""
from __future__ import annotations

import argparse
import json
import html
import math
import os
import shutil
import tempfile
import threading
from concurrent.futures import CancelledError
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from . import h21_sync as sx
from . import h22_controls as controls
from .h15_preview import Preview, valid_ports, automatic_placeholder
from .data import Run
from . import h21_measure as mx
from .h23_filter import ReadoutHeader
from . import analysis, h8_ui as ui, h12_ui as ux
import numpy as np

Qt = QtCore.Qt
COLORS = ('#60ddff','#ffb454','#a3ed78','#ff85af','#c1a4ff','#ffe379','#48dfaf','#ff9382')
MODES = ('同轴叠加','每路一栏（同一窗口）','自定义分组','每路一个独立窗口')


def number(x):
    try:
        return f'{float(x):.8g}'
    except (ValueError, TypeError):
        return '—'


class Backend:
    """Owned by one worker thread; return detached drawing arrays, never map views."""
    def __init__(self):
        self.runs = {};self.prepared=set();self.peek={};self.prefetched={}
        self.calc_tmp=None;self.owned_runs=set();self.awaiting={}

    def open(self, path):
        r = Run(path,snapshot=True)
        try:
            channels = list(r.channels)
            limits = r.bounds()
        except BaseException:
            r.close()
            raise
        self.runs[path] = r
        if limits is None and not r.snapshot_complete():self.awaiting[path]=None
        manifest=json.loads((Path(path)/'manifest.json').read_text(encoding='utf-8-sig'))
        modes={}
        index=0;slots={};wires={};verified=set();formats={}
        for port,group in enumerate(manifest['groups'],1):
            dt=str(group.get('dtype','')).lower();kind=str(group.get('interpolation','')).lower()
            mode='zoh' if dt in ('boolean','bool') or kind in ('hold','zoh') else ('linear' if kind=='linear' else 'auto')
            shape=group.get('shape')
            shape=tuple(shape) if isinstance(shape,list) and 0<len(shape)<=32 and all(type(n) is int and n>0 for n in shape) else ()
            complex_parts=group.get('complex') is True
            if shape and math.prod(shape)*(2 if complex_parts else 1)!=len(group['names']):shape=()
            labels=group.get('displayNames')
            trusted=(isinstance(labels,list) and len(labels)==len(group['names']) and
                     all(isinstance(x,str) and x.strip() and len(x)<=1024 and not any(ord(c)<32 or ord(c)==127 for c in x) for x in labels))
            for elem,raw in enumerate(group['names'],1):
                ch=channels[index];k=port,elem,raw.strip();slots[k]=ch
                if trusted:
                    label=labels[elem-1].strip();wires[port,elem,label]=ch
                    if not automatic_placeholder(label):verified.add(ch)
                else:wires[k]=ch
                formats[ch]=(dt,shape,complex_parts,group.get('precision')=='binary64-rounded');modes[ch]=mode;index+=1
        return channels, limits, modes, r.snapshot_counts(),len(manifest['groups']),slots,tuple(g.get('connected') if type(g.get('connected')) is bool else None for g in manifest['groups']),wires,(manifest.get('run_id') if isinstance(manifest.get('run_id'),str) else None),verified,formats

    def calculate(self,expression,refs,lo,hi,name,alignment,ticket=None):
        from .h22_calculation import calculate_snapshot
        if self.calc_tmp is None:self.calc_tmp=tempfile.TemporaryDirectory(prefix='fastscope-calc-')
        if ticket is not None:
            from .h22_calculation import CalculationCancelled
            if ticket.cancelled.is_set():raise CalculationCancelled()
            self.restore_limits(ticket.counts)
        values={s:(self.runs[p],ch) for s,(p,ch) in refs.items()}
        result=calculate_snapshot(expression,values,lo,hi,name,alignment,self.calc_tmp.name,
                                  **({} if ticket is None else dict(progress=ticket.report,cancel=ticket.cancelled.is_set)))
        if isinstance(result,Path):
            result=result.resolve()
            if result.parent!=Path(self.calc_tmp.name).resolve():raise RuntimeError('Unexpected calculated record location')
            self.owned_runs.add(str(result));return str(result)
        return float(result)

    def close(self, path=None):
        if path is None:
            for k in list(self.runs):
                self.close(k)
            if self.calc_tmp is not None:self.calc_tmp.cleanup();self.calc_tmp=None
        else:
            if path in self.runs:self.runs.pop(path).close()
            self.awaiting.pop(path,None);self.prepared.discard(path);self.peek.pop(path,None);self.prefetched.pop(path,None)
            if path in self.owned_runs:
                candidate=Path(path)
                if self.calc_tmp and candidate.parent==Path(self.calc_tmp.name).resolve() and not candidate.is_symlink():
                    shutil.rmtree(candidate)
                self.owned_runs.discard(path)

    def close_after_stats(self,path,pending):
        if pending is not None:
            try:pending.result()
            except Exception:pass
        self.close(path)
    def frame(self, keys, limits, budget, force, poll, follow, span, primary, pad, progress=None, enabled=None, advance=False, modes=None):
        changed=set();first_data=set()
        for k,r in self.runs.items():
            if k not in self.prepared:continue
            if k in self.awaiting and poll:
                previous=r.snapshot_counts();r.refresh_snapshot();lim=r.bounds()
                if lim is not None and self.awaiting[k] is None:self.awaiting[k]=time.monotonic()
                if r.snapshot_complete() or (lim is not None and (lim[1]>lim[0] or time.monotonic()-self.awaiting[k]>=.75)):
                    del self.awaiting[k];first_data.add(k);changed.add(k)
                elif r.snapshot_counts()!=previous:r.set_snapshot(previous)
            elif advance and r.refresh_snapshot():changed.add(k)
        bounds = {p:r.bounds() for p,r in self.runs.items()}
        available = [b for b in bounds.values() if b is not None]
        target = tuple(limits)
        if pad and available:
            lo,hi = min(b[0] for b in available), max(b[1] for b in available)
            if hi <= lo:
                lo,hi = lo-span*.5,hi+span*.5
            target = (lo,hi)
        elif follow and bounds.get(primary) is not None:
            end = bounds[primary][1]
            target = (end-span,end)
        redraw_all = force or target != tuple(limits)
        rows = {}
        done={p:r.snapshot_complete() for p,r in self.runs.items()}
        for p,r in self.runs.items():
            req=[ch for path,ch in keys if path==p];allon=[ch for path,ch in (keys if enabled is None else enabled) if path==p]
            new=p not in self.prepared or p in first_data or (p in changed and done[p] and r.peak_cache_status not in ('reused','saved','session'))
            if new:
                cb=(lambda amount,total:progress(0,1,'整条记录',amount,total)) if progress else None
                if r.prepare_index(progress=cb):self.prepared.add(p)
            if not (new or redraw_all or p in changed):continue
            # Initial overview for off-screen channels only at this exact requested resolution.
            # One retained record, 32 MiB maximum; panning never requests off-screen rows.
            mode_map={ch:(modes or {}).get((p,ch),'auto') for ch in allon}
            ck=(target,budget,r.snapshot_counts(),tuple(mode_map.items()));cache=self.peek.get(p);hit=cache[1] if cache and cache[0]==ck else {}
            prime=allon[:max(0,(32<<20)//max(16,budget*16))] if new else []
            need=list(dict.fromkeys(ch for ch in req+prime if ch not in hit))
            livecb=(lambda amount,total:progress(0,1,'当前实时数据组',amount,total)) if progress and not done[p] else None
            edges={}
            values=r.read_display_many(need,*target,max_points=budget,modes=mode_map,edges=edges,progress=livecb) if need else {}
            out={ch:(x,y,edges[ch]) for ch,(x,y) in values.items()}
            if new:
                previews={ch:out[ch] for ch in prime if ch in out}
                if sum(x.nbytes+y.nbytes for x,y,_ in previews.values())<=32<<20:
                    self.peek.clear();self.peek[p]=(ck,previews)
                self.prefetched[p]=len(previews)
            for ch in req:
                xy=hit[ch] if ch in hit else out[ch]
                rows[p,ch]=xy
        return rows,bounds,target,bool(changed),done,tuple(self.prepared),{p:r.snapshot_counts() for p,r in self.runs.items()}

    def restore_limits(self,counts):
        for p,cap in counts.items():
            r=self.runs.get(p)
            if r and r.snapshot_counts()!=cap:
                r.set_snapshot(cap);self.peek.pop(p,None)
                if not any(cap) and not r.snapshot_complete():self.awaiting.setdefault(p,None)
    def cursor_values(self, keys, a, b):
        # Only two binary searches per displayed channel. No interval stats,
        # full-history scan, interpolation or dependency on plot downsampling.
        values={}
        for path in dict.fromkeys(k[0] for k in keys):
            names=[ch for p,ch in keys if p==path];r=self.runs[path]
            aa=r.nearest_many(names,a);bb=r.nearest_many(names,b)
            values.update({(path,ch):((path,ch),aa[ch],bb[ch]) for ch in names})
        return [values[k] for k in keys]

    def measure(self, keys, a, b, threshold, modes):
        from .interval import measure
        return [(p,ch,measure(self.runs[p],ch,min(a,b),max(a,b),threshold,modes.get((p,ch),'auto'))) for p,ch in keys]

    def auto_y(self,keys,limits,modes=None):
        out={}
        for p in dict.fromkeys(path for path,ch in keys):
            channels=[ch for path,ch in keys if path==p]
            values=self.runs[p].read_display_many(channels,*limits,max_points=1024,modes={c:(modes or {}).get((p,c),'auto') for c in channels})
            for ch,(_,v) in values.items():
                vv=v[np.isfinite(v)]
                if len(vv):out[p,ch]=(float(vv.min()),float(vv.max()))
        return out

    def archive(self,source,dest):
        from .archive import save_record
        if not self.runs[source].snapshot_complete():raise ValueError('当前为历史快照，无法另存为完整录波。请先结束仿真，再点“视图 → 刷新快照一次”或重新打开。')
        return str(save_record(source,dest))
    def analyze(self, kind, key, a, b, other=None, option=None):
        r=self.runs[key[0]]
        if kind=='csv':
            return analysis.write_csv(option,r.iter_raw(key[1],a,b),key[1])
        t,y=r.raw(key[1],a,b,max_samples=1_000_000)
        if kind=='frequency':
            return analysis.estimate_frequency(t,y,level=option)
        if kind=='fft':
            f,amp,rs=analysis.spectrum(t,y,**(option or {}));return f,amp,rs,len(t)
        if kind=='arithmetic':
            t2,y2=self.runs[other[0]].raw(other[1],a,b,max_samples=1_000_000)
            return analysis.calculate(t,y,t2,y2,option)
        raise ValueError('未知分析操作')


def interval_job(keys,a,b,threshold,modes,stop,counts,meter=None):
    """Isolated readers: long exact interval statistics never serialize the live IO worker."""
    from .interval import measure
    class Checked:
        def __init__(self,reader,index):self.reader=reader;self.index=index;self.pass_no=0
        def iter_raw(self,*args,**kwargs):
            level=self.pass_no;self.pass_no+=1
            def update(done,total):
                if stop.is_set():raise CancelledError()
                meter.set(self.index,(level+done/max(total,1))/2)
            if meter is not None:kwargs['progress']=update
            for batch in self.reader.iter_raw(*args,**kwargs):
                if stop.is_set():raise CancelledError()
                yield batch
    cache={};rows=[]
    try:
        for index,(path,ch) in enumerate(keys):
            if stop.is_set():raise CancelledError()
            if path not in cache:cache[path]=Run(path,snapshot=counts[path])
            rows.append((path,ch,measure(Checked(cache[path],index),ch,min(a,b),max(a,b),threshold,modes[(path,ch)])))
            if meter is not None:meter.set(index+1,0.)
        return rows
    finally:
        for run in cache.values():run.close()

class OwnerWatch(QtCore.QObject):
    showRequested=QtCore.Signal()
    closed=QtCore.Signal()
    configRequested=QtCore.Signal(int)
    previewRequested=QtCore.Signal(object)
    switchRequested=QtCore.Signal(str,str)
    def start(self,fd=0):
        def read():
            buf=b''
            try:
                while True:
                    data=os.read(fd,1024)
                    if not data:break
                    buf+=data
                    while b'\n' in buf:
                        line,buf=buf.split(b'\n',1)
                        line=line.rstrip(b'\r')
                        if line==b'SHOW':self.showRequested.emit()
                        elif line.startswith(b'CONFIG\t'):
                            raw=line[7:]
                            if 1<=len(raw)<=3 and raw.isdigit() and 1<=int(raw)<=128:self.configRequested.emit(int(raw))
                        elif line.startswith(b'PREVIEW\t'):
                            try:
                                h=line[8:]
                                if len(h)>122880 or len(h)%2:continue
                                obj=json.loads(bytes.fromhex(h.decode('ascii')).decode('utf-8'))
                                if valid_ports(obj) is not None:self.previewRequested.emit(obj)
                            except (ValueError,UnicodeError,RecursionError):pass
                        elif line.startswith(b'SWITCH\t'):
                            try:
                                _,token,h=line.split(b'\t')
                                if len(h)>32768 or not h or len(h)%2:continue
                                token=token.decode('ascii')
                                if token!='-' and not valid_token(token):continue
                                dest=bytes.fromhex(h.decode('ascii')).decode('utf-8')
                                if '\0' not in dest and Path(dest).is_absolute():self.switchRequested.emit(dest,token)
                            except (ValueError,UnicodeError):pass
                    if len(buf)>123000: return
            except OSError:pass
            try:self.closed.emit()
            except RuntimeError:pass
        threading.Thread(target=read,daemon=True,name='FastScope-Owner').start()

class ScopeViewBox(pg.ViewBox):
    """Rubber-band interaction in viewport coordinates; apply ranges only on release."""
    resetRequested=QtCore.Signal()
    rangeCommitted=QtCore.Signal(bool,bool)

    def __init__(self):
        super().__init__()
        self.setMouseMode(self.PanMode)
        # The gestures are fixed. Keep the useful pg context menu (axis ranges,
        # grid etc.), but hide its generic Mouse Mode submenu to avoid conflicts.
        if self.menu is not None:
            for action in self.menu.actions():
                sub=action.menu()
                if sub and any(a in sub.actions() for a in self.menu.mouseModes):action.setVisible(False)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._pan_vp=None
        self.axis_lock=None
        self.dragging=False
        self._cancelled=False
        self._origin=QtCore.QPointF()
        # Cosmetic pen stays crisp at high zoom and HiDPI; this transient item
        # is in ViewBox pixels, not in data space, and never influences autorange.
        self.band=W.QGraphicsRectItem(self)
        pen=pg.mkPen('#57e8ff',width=2); pen.setCosmetic(True)
        self.band.setPen(pen);self.band.setBrush(pg.mkBrush(35,185,225,64))
        self.band.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.band.setZValue(1e9);self.band.hide()
        self.setFlag(W.QGraphicsItem.GraphicsItemFlag.ItemIsFocusable,True)

    def linkedViewChanged(self,view,axis):
        # All scopes share numeric time, not desktop pixel positions. Native pg
        # changes the X range when a Y tick label widens, or floating windows move.
        if axis!=self.XAxis or not isinstance(view,ScopeViewBox):
            return super().linkedViewChanged(view,axis)
        if self.linksBlocked:return
        limits=view.viewRange()[0]
        if self.viewRange()[0]==limits:return
        blocked=view.linksBlocked;view.blockLink(True)
        try:self.setXRange(*limits,padding=0)
        finally:view.blockLink(blocked)

    def end_hand(self):
        if self._pan_vp is not None:
            self._pan_vp.unsetCursor();self._pan_vp=None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def cancel_selection(self):
        if self.dragging:self._cancelled=True
        self.dragging=False;self.band.hide()
        self.end_hand()

    def keyPressEvent(self,ev):
        if ev.key()==Qt.Key.Key_Escape and self.dragging:
            self.cancel_selection();ev.accept();return
        if ev.key()==Qt.Key.Key_Home:
            self.cancel_selection();self.resetRequested.emit();ev.accept();return
        super().keyPressEvent(ev)

    def showAxRect(self,ax,**kwargs):
        before=self.viewRange();super().showAxRect(ax,**kwargs);after=self.viewRange()
        self.rangeCommitted.emit(before[0]!=after[0],before[1]!=after[1])
    def wheelEvent(self,ev,axis=None):
        if axis is None:axis={0:0,1:1}.get(getattr(self,"zoom_mode",2))
        before=self.viewRange()
        # AxisItem forwards its own local coordinates: scene position is common to both paths.
        mask=[bool(flag and (axis is None or axis==i)) for i,flag in enumerate(self.state['mouseEnabled'])]
        scale=1.02**(ev.delta()*self.state['wheelScaleFactor'])
        self._resetTarget();self.scaleBy([scale if flag else None for flag in mask],self.mapSceneToView(ev.scenePos()))
        ev.accept();self.sigRangeChangedManually.emit(mask)
        after=self.viewRange();self.rangeCommitted.emit(before[0]!=after[0],before[1]!=after[1])
    def mouseDragEvent(self,ev,axis=None):
        button=ev.button()
        if button in (Qt.MouseButton.LeftButton,Qt.MouseButton.MiddleButton):
            if ev.isStart():
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.setCursor(Qt.CursorShape.ClosedHandCursor if button==Qt.MouseButton.LeftButton else Qt.CursorShape.ArrowCursor)
                views=self.scene().views()
                if views and button==Qt.MouseButton.LeftButton:
                    self._pan_vp=views[0].viewport()
                    self._pan_vp.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.sigRangeChangedManually.emit([axis!=1,axis!=0])
            try:return super().mouseDragEvent(ev,axis=axis)
            finally:
                if ev.isFinish():self.end_hand();self.rangeCommitted.emit(axis!=1,axis!=0)
        if button!=Qt.MouseButton.RightButton:return super().mouseDragEvent(ev,axis=axis)
        ev.accept()
        if ev.isStart():
            self._cancelled=False; self.dragging=True;self.axis_lock=axis if axis is not None else {0:0,1:1}.get(getattr(self,"zoom_mode",2))
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            # AxisItem forwards the SAME drag event, whose pos() is axis-local.
            # Scene coordinates are the common frame for all three gestures.
            self._origin=self.mapFromScene(ev.buttonDownScenePos(button))
            self.sigRangeChangedManually.emit([axis!=1,axis!=0])
        if self._cancelled:
            if ev.isFinish():self._cancelled=False
            return
        if not self.dragging:return
        axis=self.axis_lock
        limits=QtCore.QRectF(0,0,self.width(),self.height())
        pos=self.mapFromScene(ev.scenePos())
        dest=QtCore.QPointF(max(0.,min(limits.right(),pos.x())),max(0.,min(limits.bottom(),pos.y())))
        origin=QtCore.QPointF(max(0.,min(limits.right(),self._origin.x())),max(0.,min(limits.bottom(),self._origin.y())))
        # Intersecting a zero-height QRectF discards its X span: a perfectly
        # horizontal drag must remain valid in the time-only tool.
        rect=QtCore.QRectF(origin,dest).normalized()
        if axis==0:rect.setTop(0.);rect.setBottom(limits.bottom())
        elif axis==1:rect.setLeft(0.);rect.setRight(limits.right())
        if not ev.isFinish():
            # Width/height >= 1 also makes near-horizontal/vertical drafts visible.
            painted=QtCore.QRectF(rect);painted.setWidth(max(1.,rect.width()));painted.setHeight(max(1.,rect.height()))
            self.band.setRect(painted);self.band.show()
            return
        self.dragging=False;self.band.hide()
        if (axis!=1 and rect.width()<4.) or (axis!=0 and rect.height()<4.):return
        selected=self.childGroup.mapRectFromParent(rect).normalized()
        before=QtCore.QRectF(self.viewRect())
        if axis==0:
            self.setXRange(selected.left(),selected.right(),padding=0)
        elif axis==1:
            self.setYRange(selected.top(),selected.bottom(),padding=0)
        else:
            self.setRange(rect=selected,padding=0)
        self.rangeCommitted.emit(axis!=1,axis!=0)
        # Preserve native pg zoom history navigation for box selections.
        if self.axHistoryPointer<0:
            self.axHistory=[before];self.axHistoryPointer=0
        self.axHistoryPointer+=1
        self.axHistory=self.axHistory[:self.axHistoryPointer]+[QtCore.QRectF(self.viewRect())]
        self.sigRangeChangedManually.emit([axis!=1,axis!=0])


class CompactYAxis(pg.AxisItem):
    # Label formatting only; neither sample values nor measured coordinates change.
    widthChanged=QtCore.Signal()
    def __init__(self):
        super().__init__(orientation='left');self._reported=None
    def tickStrings(self,values,scale,spacing):
        if self.logMode or len(values)==0:return super().tickStrings(values,scale,spacing)
        vals=[float(v)*scale for v in values]
        precision=getattr(self,'precision',3)
        def trim(t):return t.rstrip('0').rstrip('.') if '.' in t else t
        def fmt(v):
            # Preserve the familiar scientific notation for extreme scales,
            # but cap *displayed* mantissas / ordinary decimals at three.
            if 'e' in format(v,'.6g'):
                m,e=format(v,f'.{precision}e').split('e');return trim(m)+'e'+str(int(e))
            t=trim(format(v,f'.{precision}f'))
            return '0' if t in ('-0','') else t
        labels=[fmt(v) for v in vals]
        if getattr(self,'_drawing',False):return labels
        seen=set();return [label if not(label in seen or seen.add(label)) else '' for label in labels]
    def generateDrawSpecs(self,painter):
        self._drawing=True
        try:spec=super().generateDrawSpecs(painter)
        finally:self._drawing=False
        if spec is None:return None
        axis,ticks,text=spec
        # pg invokes tickStrings for each major/minor tier separately; dedup AFTER
        # its own clipping/layout so an offscreen tick cannot hide an onscreen label.
        keep={};mid=self.boundingRect().center().y()
        for i,(rect,_,label) in enumerate(text):
            score=abs(rect.center().y()-mid)
            if label not in keep or score<keep[label][0]:keep[label]=(score,i)
        ids={item[1] for item in keep.values()}
        return axis,ticks,[v for i,v in enumerate(text) if i in ids]
    def _updateMaxTextSize(self,x):
        super()._updateMaxTextSize(x)
        if getattr(self,'_reported',None)!=self.textWidth:
            self._reported=self.textWidth;self.widthChanged.emit()

class FloatingPlot(W.QWidget):
    closing = QtCore.Signal(object)
    def __init__(self):
        super().__init__()
        self.widget=pg.PlotWidget(viewBox=ScopeViewBox(),axisItems={'left':CompactYAxis()})
        layout=W.QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.addWidget(self.widget)
    def getPlotItem(self):
        return self.widget.getPlotItem()
    def closeEvent(self, ev):
        super().closeEvent(ev)
        self.closing.emit(self)


def valid_token(t):
    return isinstance(t,str) and len(t)==32 and all(c in '0123456789abcdef' for c in t)

class PathLabel(W.QLabel):
    """Full path retained for tooltip/clipboard; only paint width-dependent text."""
    def __init__(self):
        super().__init__();self.path='';self.prefix='';self.setMinimumWidth(0)
        self.setSizePolicy(W.QSizePolicy.Policy.Ignored,W.QSizePolicy.Policy.Preferred)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.customContextMenuRequested.connect(self.menu)
    def setPath(self,path,prefix=''):
        self.path=str(path);self.prefix=prefix;self.setToolTip(self.path);self.render_path()
    def render_path(self):
        self.setText(self.fontMetrics().elidedText(self.prefix+self.path,Qt.TextElideMode.ElideMiddle,max(0,self.contentsRect().width())))
    def resizeEvent(self,e):
        super().resizeEvent(e);self.render_path()
    def copy_path(self):
        if self.path:W.QApplication.clipboard().setText(self.path)
    def menu(self,pt):
        if self.path:
            m=W.QMenu(self);m.addAction('复制完整路径',self.copy_path);m.exec(self.mapToGlobal(pt))

class ScopeWindow(W.QMainWindow):
    def __init__(self, paths=(), auto_follow=False, owned=False, token=None, ports=None, preview_dir=None, history=False, owner_title=('','','')):
        super().__init__()
        self.setWindowTitle('FastScope | 完整历史录波（独立查看）' if history else 'FastScope | Simulink 波形查看器')
        self.resize(1230,760)
        self.history=bool(history);self.history_windows=[]
        self.owned=owned;self.token=token if owned and valid_token(token) else None;self.bus=None;self.bus_last=None;self.sync_at=0.;self.sync_guard=False;self.sync_local=False
        self.remote_leader=False;self.switch_pending=None;self.switching=None;self.deferred_preview=None;self.indexed=()
        self.engine = Backend()
        self.executor = ThreadPoolExecutor(max_workers=1,thread_name_prefix='FastScope-IO')
        self.future = None
        self.job = ''
        self.queue = deque()
        self.counts={};self.refresh_serial=0;self.refresh_consumed=0;self.configured_ports=None;self.config_node=None;self.record_ports={};self.record_slots={};self.wired={};self.wire_slots={};self.display_names={};self.verified_display={};self.formats={};self.run_ids={};self.preview=Preview(self)
        self.auto_follow = auto_follow
        self.opening = set()
        self.paths = {}   # path -> channel list, primary is first
        self.alias = {}
        self.keys = []
        self.plots = []
        self.curves = {}
        self.plots_by_key = {}
        self.windows = []
        self.lines = []
        self.y_pairs={};self.y_saved={};self.y_pending=set();self.y_busy=False
        self.result_windows=[]
        self.cursor_dirty=False;self.cursor_rev=0;self.next_cursor_read=0.
        self.measure_choices=dict.fromkeys(mx.KINDS);self.x_note=self.x_note_vb=self.x_note_anchor=self.x_note_stamp=None
        self.cursor = [0.,.5]
        self.cursor_busy = self.tree_busy = self.range_busy = False
        self.rev = self.measure_rev = 0
        self.dirty = True
        self.fit_pending = True
        self.last_poll = 0.
        self.bounds = {}
        self.error_paused = False
        self.styles={};self.hints={};self.markers={};self.stat_cols=list(ui.DEFAULT_COLS);self.threshold=None;self.stats_dialog=None;self.y_ticket=0
        self.background='#18212b';self.model_primary=None;self.model_suspended=False;self.restoring=False;self.calc_dialog=None;self.derived_paths=set();self.calc_ids={};self.calc_next=1;self.calc_meta={};self.calc_epochs={};self.calc_serial=0;self.calc_pending=None
        self.layout_timer=QtCore.QTimer(self);self.layout_timer.setInterval(45);self.layout_timer.setSingleShot(True);self.layout_timer.timeout.connect(self.flush_layout);self.last_plot=None;self.model_x_seed=False;self.restored_cursor=False
        self.stats_executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='FastScope-Stats')
        self.stats_future=None;self.stats_stop=None;self.stats_dirty=False;self.stats_due=0.;self.stats_next=0.;self.stats_key=None
        self.open_deadline={};self.retry_open={};self.run_done={};self.first_frame=True;self.stage='';self.display_issue='';self.copy_toast=None
        self.load_pending=set();self.load_started=0.;self.progress_lock=threading.Lock();self.progress_value=None;self.progress_serial=0
        self.closing_event=threading.Event();self.panel_ratio=.32;self.applying_layout=False
        self.zoom_mode=2;self.fit_cursor=None
        self.axis_timer=QtCore.QTimer(self);self.axis_timer.setSingleShot(True);self.axis_timer.setInterval(12);self.axis_timer.timeout.connect(self.align_axes)
        self.cursor_drag=None;self.x_unit='auto';self.axis_y={};self.explicit_x=None;self.view_ready=False;self.view_suspended=False;self.last_dir=''
        app=W.QApplication.instance()
        if app.windowIcon().isNull():app.setWindowIcon(ux.app_icon())
        self.setWindowIcon(app.windowIcon());self.peer_controller=sx.Controller(self,owner_title,paths);self._build()
        for sig in (self.sync.toggled,self.span.valueChanged,self.follow.toggled,self.cursors.toggled,self.y_cursors.toggled):sig.connect(self.schedule_layout)
        self.style_plots()
        W.QApplication.instance().installEventFilter(self)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        if self.owned and not paths:self.preview.bridge(preview_dir)
        if self.owned and ports is not None:self.configure_ports(ports)
        if self.owned and paths:
            source=Path(paths[0]).expanduser()
            self.preview.primary=str((source.parent if source.name=='manifest.json' else source).resolve())
        for path in paths:
            self.open_run(path)

    def _build(self):
        bar = self.addToolBar('波形'); bar.setMovable(False)
        self.mode=W.QComboBox(); self.mode.addItems(MODES); self.mode.setCurrentIndex(1)
        self.mode.currentIndexChanged.connect(self.rebuild)
        self.follow=W.QCheckBox('实时跟随'); self.follow.setToolTip('开启时显示主仿真最新时刻；关闭后固定当前数据快照，后台继续采集；视图菜单可刷新一次')
        self.follow.toggled.connect(self.follow_changed)
        self.span=W.QDoubleSpinBox(self);self.span.hide();self.span.setDecimals(15);self.span.setRange(1e-15,1e15)
        self.span.setValue(.01); self.span.setSuffix(' s'); self.span.setToolTip('跟随时显示的时间跨度（秒）')
        self.span.valueChanged.connect(self.invalidate)
        self.cursors=W.QCheckBox('X 游标'); self.cursors.setToolTip('两条竖线，读取时间差和原始采样值'); self.cursors.toggled.connect(self.cursor_toggled); self.cursors.setParent(self)
        self.y_cursors=W.QCheckBox('Y 游标');self.y_cursors.setToolTip('各图独立的两条水平参考线：Y-A、Y-B 和差值，不会改变时间轴');self.y_cursors.toggled.connect(self.show_y_cursors);self.y_cursors.setParent(self)
        self.cursors.hide();self.y_cursors.hide()
        bar.setIconSize(QtCore.QSize(24,24));bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        ui.commands(self,bar)
        gap=W.QWidget();gap.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Preferred);bar.addWidget(gap)
        self.sync=sx.SyncButton('同步时间轴');self.sync.setToolTip('选择同一轮仿真已打开的实时或历史窗口，只同步 X 轴；不同轮次不联动。')
        self.sync.setEnabled(bool(self.token));self.sync.toggled.connect(self.sync_toggle)
        for widget in (self.follow,self.sync,self.mode):bar.addWidget(widget)
        side=W.QWidget(); lay=W.QVBoxLayout(side)
        self.table=ui.LegacyTable(0,3,self);self.table.parent_scope=self;self.table.hide();self.tree=ui.SignalTree(self)
        self.table.setHorizontalHeaderLabels(['通道','记录','组'])
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1,81); self.table.setColumnWidth(2,45)
        self.table.itemChanged.connect(self.item_changed)
        self.side_split=W.QSplitter(Qt.Orientation.Vertical)
        self.side_split.setChildrenCollapsible(False);self.side_split.addWidget(self.tree);self.tree.setMinimumHeight(60)
        lay.addWidget(self.side_split,1)
        self.readout=W.QGroupBox('X 游标最近原始样本');rl=W.QVBoxLayout(self.readout);rl.setContentsMargins(2,2,2,2)
        # ReadoutHeader's toolbutton already paints “通道 ▾”. An additional
        # native header label underneath it ghosts when the button is not hovered.
        self.points=W.QTableWidget(0,4);self.points.setHorizontalHeader(ReadoutHeader(self,self.points));self.points.setHorizontalHeaderLabels(['','A 值','B 值','B−A'])
        self.points.horizontalHeaderItem(0).setData(Qt.ItemDataRole.AccessibleTextRole,'通道')
        self.points.verticalHeader().hide();self.points.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.points.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        self.points.setToolTip('最近原始采样点；超出记录范围时显示端点。悬停 A/B 数值可查看实际采样时刻。')
        rl.addWidget(self.points);self.side_split.addWidget(self.readout);self.readout.hide()
        self.side_split.setStretchFactor(0,2);self.side_split.setStretchFactor(1,1)
        self.side_split.splitterMoved.connect(self.panel_moved)
        self.info=W.QPlainTextEdit(); self.info.setReadOnly(True)
        self.info.setPlaceholderText('开启双游标并拖动 A/B；点击“区间统计”查看原始采样的数值和统计。')
        self.info.setMaximumHeight(130);self.info.hide()
        self.info.textChanged.connect(lambda:self.info.setVisible(bool(self.info.toPlainText()) and not self.info.toPlainText().startswith('已统计 ')))
        lay.addWidget(self.info)
        self.graphics=pg.GraphicsLayoutWidget()
        self.scroll=W.QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setWidget(self.graphics)
        self.scroll.verticalScrollBar().valueChanged.connect(self.invalidate)
        self.splitter=W.QSplitter(); self.splitter.addWidget(side); self.splitter.addWidget(self.scroll)
        self.splitter.setSizes([320,900]);self.splitter.splitterMoved.connect(self.schedule_layout); self.setCentralWidget(self.splitter)
        self.overlay=W.QFrame(self.scroll.viewport());self.overlay.setObjectName('loadCard')
        self.overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.overlay.setStyleSheet('QFrame#loadCard {background:#243344;border:1px solid #789bb7;border-radius:8px;} QFrame#loadCard QLabel {color:#f3f7fa;}')
        ol=W.QVBoxLayout(self.overlay);self.overlay_title=W.QLabel('正在加载波形');font=self.overlay_title.font();font.setBold(True);self.overlay_title.setFont(font);ol.addWidget(self.overlay_title)
        self.overlay_detail=W.QLabel();self.overlay_detail.setWordWrap(True);ol.addWidget(self.overlay_detail);self.overlay_bar=W.QProgressBar()
        ol.addWidget(self.overlay_bar);self.overlay.hide()
        self.stage_label=W.QLabel();self.stage_bar=W.QProgressBar();self.stage_bar.setRange(0,0);self.stage_bar.setFixedWidth(80);self.stage_bar.setFixedHeight(12);self.stage_bar.setTextVisible(False)
        self.path_label=PathLabel();self.statusBar().addWidget(self.path_label,1)
        self.statusBar().addPermanentWidget(self.stage_label);self.statusBar().addPermanentWidget(self.stage_bar);self.set_stage('就绪',False)
        self.statusBar().showMessage('打开含 manifest.json 的数据目录；可打开多次对比不同仿真。')

    def configure_ports(self,n):
        if not self.owned or type(n) is not int or not 1<=n<=128:return
        self.configured_ports=n
        self.preview.configure(n)
    def configure_preview(self,obj):
        if not self.owned:return
        pending=self.switch_pending or self.switching
        if pending:
            self.deferred_preview=(pending[0],obj);return
        self.preview.names(obj)
    def apply_switched_preview(self,path):
        if not self.deferred_preview or self.deferred_preview[0]!=path:return
        _,obj=self.deferred_preview;self.deferred_preview=None
        self.preview.names(obj)
    def refresh_once(self):
        if self.paths:
            self.refresh_serial+=1;self.invalidate()
    def position_overlay(self):
        parent=self.overlay.parentWidget()
        width=max(120,min(440,parent.width()-28));self.overlay.setFixedWidth(width)
        self.overlay.adjustSize();self.overlay.move(max(0,(parent.width()-width)//2),max(0,(parent.height()-self.overlay.height())//2))
    def progress_writer(self):
        self.progress_serial+=1;token=self.progress_serial
        with self.progress_lock:self.progress_value=None
        def callback(idx,n,ch,done,total):
            if self.closing_event.is_set():raise CancelledError()
            with self.progress_lock:
                if self.progress_serial==token:self.progress_value=(idx,n,ch,done,total)
        return callback
    def update_overlay(self):
        if not self.load_pending or self.closing_event.is_set():
            self.overlay.hide();return
        if time.monotonic()-self.load_started<.18:return
        with self.progress_lock:pr=self.progress_value
        if pr and self.job=='frame' and self.future is not None:
            i,n,ch,done,total=pr
            pct=min(100,100*done//total) if total else 0
            self.overlay_title.setText('正在建立'+ch+'的波形索引')
            units='MiB' if total>=1048576 else 'KiB' if total>=1024 else 'B';unit={'MiB':1048576,'KiB':1024,'B':1}[units]
            self.overlay_detail.setText(f'{ch}\n索引已处理 {done/unit:,.2f} / {total/unit:,.2f} {units}')
            self.overlay_bar.setRange(0,100);self.overlay_bar.setValue(pct);self.overlay_bar.setFormat('索引 %p%')
        else:
            self.overlay_title.setText('正在打开波形');self.overlay_detail.setText(self.stage or '等待读取记录…')
            self.overlay_bar.setRange(0,0);self.overlay_bar.setFormat('')
        self.position_overlay();self.overlay.show();self.overlay.raise_()
    def set_stage(self,text,busy):
        self.stage=text;self.stage_label.setText(text);self.stage_label.setVisible(bool(text) and not text.startswith(('就绪','已完成 · t=','固定快照 · t=','实时接收 · t=','实时监视 · t=')));self.stage_bar.setVisible(busy)
    def update_stage(self,grew):
        if self.opening or not self.paths:return
        primary=next(iter(self.paths));b=self.bounds.get(primary)
        if self.owned and primary==self.preview.primary and not self.keys and self.preview.named:
            self.set_stage('等待仿真 · 当前接线尚无匹配录波' if self.preview.active() else '当前 Scope 没有已连接信号',False);return
        if self.run_done.get(primary):self.set_stage('已完成'+(' · 无样本' if b is None else ' · t='+number(b[1])+' s'),False)
        elif b is None:self.set_stage('等待仿真首批数据…',True)
        elif not self.follow.isChecked():self.set_stage('固定快照 · t='+number(b[1])+' s',False)
        else:self.set_stage(('实时接收' if grew else '实时监视')+' · t='+number(b[1])+' s',False)
    def sync_toggle(self,on):
        try:self.peer_controller.route()
        except (OSError,ValueError) as exc:
            self.sync.setChecked(False);self.statusBar().showMessage(str(exc))
    def sync_tick(self):
        self.peer_controller.tick()
        if not self.bus or not self.view_ready or not self.plots or self.switching or self.switch_pending or not self.paths or not self.peer_controller.source()[1] or self.peer_controller.bus_key[0]!=self.peer_controller.source()[0]:return
        now=time.monotonic()
        if now<self.sync_at:return
        self.sync_at=now+.09
        try:
            event=self.bus.poll()
            if event and not (event[2] and self.sync_local and self.bus_last is not None and self._xlim()!=self.bus_last):
                lo,hi,follow=event;self.sync_local=False
                self.sync_guard=True
                try:
                    self.follow.setChecked(False);self.fit_pending=False;self.plots[0].setXRange(lo,hi,padding=0)
                    self.remote_leader=True;self.invalidate()
                finally:self.sync_guard=False
                self.bus_last=self._xlim();return
            xx=self._xlim();self.sync_local=False
            if xx==self.bus_last:return
            self.remote_leader=False;self.bus.publish(*xx,follow=self.follow.isChecked());self.bus_last=xx
        except (OSError,ValueError) as exc:
            self.sync.setChecked(False);self.statusBar().showMessage('时间同步不可用：'+str(exc))
    def request_switch(self,path,token):
        if not self.owned:return
        path=str(Path(path).resolve())
        if path not in self.paths:self.switch_pending=(path,token)
    def start_switch(self):
        if not self.switch_pending or self.switching or self.opening or self.queue or self.future is not None:return
        path,token=self.switch_pending;self.switch_pending=None
        if path in self.paths:return
        self.switching=(path,token);self.opening.add(path);self.open_deadline[path]=time.monotonic()+30
        self.load_pending.add(path);self.load_started=time.monotonic();self.set_stage('连接本次仿真…',True);self.queue.append(('open',(path,)))
    def finish_switch(self,path,res):
        # The old frame is already consumed on this serialized queue. Replace primary
        # only after the new manifest opened; explicitly added comparison records survive.
        old=self.preview.primary if self.preview.primary in self.paths else None;_,token=self.switching;self.switching=None
        self.opening.discard(path);self.open_deadline.pop(path,None);self.first_frame=True;self.counts[path]=res[3];self.record_ports[path]=res[4];self.record_slots[path]=res[5];self.wired[path]=res[6];self.bind_wire_names(path,res);self.preview.primary=path;self.preview.fresh=True
        if not old:
            self.token=token if valid_token(token) else None;self.sync.setEnabled(bool(self.token))
            self.hints.update({(path,c):v for c,v in res[2].items()});self.add_rows(path,res[0])
            if len(self.paths)>1:
                self.paths={path:self.paths[path],**self.paths};self.model_primary=path;self.model_suspended=self.view_suspended=True;self.preview.transfer(path)
            return
        self.prune_calculations(old);self.save_view();self.flush_layout();conf=self.layout_data();follow=self.follow.isChecked();xx=self._xlim()
        opt=self.sync.isChecked();self.sync.setChecked(False);self.token=token if valid_token(token) else None;self.sync.setEnabled(bool(self.token))
        old_alias=self.alias[old];self.measure_rev+=1;self.cursor_rev+=1;self.y_ticket+=1
        if self.stats_stop:self.stats_stop.set()
        self.queue.append(('close_after_stats',(old,self.stats_future)))
        self.tree_busy=True
        try:
            for i in reversed(range(len(self.keys))):
                if self.keys[i][0]==old:self.table.removeRow(i);del self.keys[i]
        finally:self.tree_busy=False
        del self.paths[old];del self.alias[old];self.calc_epochs.pop(old,None)
        self.counts.pop(old,None);self.record_ports.pop(old,None);self.load_pending.discard(old);self.bounds.pop(old,None);self.run_done.pop(old,None);self.model_primary=None;self.view_ready=False
        self.styles={k:v for k,v in self.styles.items() if k[0]!=old};self.hints={k:v for k,v in self.hints.items() if k[0]!=old}
        self.hints.update({(path,c):v for c,v in res[2].items()})
        self.add_rows(path,res[0]);self.paths={path:self.paths[path],**self.paths};self.alias[path]=old_alias
        # Carry old recorded styles/aliases only to the same port/element/name.
        before=self.wire_slots.pop(old,{});self.display_names.pop(old,None);self.verified_display.pop(old,None);self.formats.pop(old,None);self.run_ids.pop(old,None);self.record_slots.pop(old,None);self.wired.pop(old,None);after=self.wire_slots.get(path,{})
        safe={c for key,c in after.items() if before.get(key)==c}
        for field in ('records','styles','axis_y'):
            if conf.get(field):conf[field][0]={k:v for k,v in conf[field][0].items() if k in safe}
        self.apply_layout(conf);self.preview.transfer(path);self.applying_layout=True
        try:self.follow.setChecked(follow)
        finally:self.applying_layout=False
        self.fit_pending=False
        if self.plots and not follow:self.plots[0].setXRange(*xx,padding=0)
        self.model_primary=path
        self.model_suspended=len(set(self.paths)-self.derived_paths)>1;self.view_suspended=self.model_suspended
        self.sync.setChecked(opt and bool(self.token));self.invalidate();self.request_cursor_read();self.schedule_stats()
    def choose_sibling(self,parent):
        parent=Path(parent)
        try:children=sorted(c.name for c in parent.iterdir() if c.is_dir() and (c/'manifest.json').is_file() and str(c.resolve()) not in self.paths)
        except OSError:children=[]
        if not children:
            self.statusBar().showMessage('未找到其他未加载的 Scope 录波。');return False
        name,ok=W.QInputDialog.getItem(self,'选择 Scope','选择本轮要添加的 Scope 录波：',children,0,False)
        if ok:self.open_run(parent/name)
        return True
    def choose_run(self):
        path=W.QFileDialog.getExistingDirectory(self,'选择 Scope 录波或某轮仿真目录',self.last_dir or (str(Path(next(iter(self.paths))).parent) if self.paths else ''))
        if not path:return
        parent=Path(path)
        if not (parent/'manifest.json').is_file() and self.tree.generation(parent/'_')[1]:
            self.choose_sibling(parent);return
        self.open_run(path)

    def open_run(self,path,derived=False):
        path=Path(path).expanduser()
        if path.name=='manifest.json': path=path.parent
        path=str(path.resolve())
        if path in self.paths:
            if self.owned and path==self.preview.primary:self.open_full_history()
            return
        if path in self.opening:return
        if not self.paths:
            self.follow.setEnabled(False);self.view_ready=False;self.view_suspended=False
        if self.paths:
            self.save_view()
            if not derived:self.view_suspended=True
        if derived:self.derived_paths.add(path)
        if self.model_primary and path!=self.model_primary and not derived:
            self.flush_layout();self.model_suspended=True
        if not self.load_pending:self.load_started=time.monotonic()
        self.load_pending.add(path)
        self.open_deadline[path]=time.monotonic()+30.;self.set_stage('连接记录 / 读取通道…',True)
        self.opening.add(path); self.queue.append(('open',(path,)))
        self.statusBar().clearMessage();self.path_label.setPath(path,'打开：')

    def prune_calculations(self,source,valid=None):
        for p,meta in list(self.calc_meta.items()):
            if any(k[0]==source and (valid is None or k[1] not in valid) for k in meta['keys']):
                if p in self.paths:self.remove_run(p)
                else:self.calc_meta.pop(p,None)  # pending open will discard its owned temp

    def remove_run(self,path=None):
        i=self.table.currentRow()
        if not isinstance(path,str) and not (0<=i<len(self.keys)):return
        p=path if isinstance(path,str) else self.keys[i][0]
        if p not in self.paths:return
        self.prune_calculations(p)
        self.derived_paths.discard(p);self.calc_meta.pop(p,None);self.calc_epochs.pop(p,None)
        self.cursor_rev+=1;self.y_ticket+=1
        self.measure_rev+=1
        if self.stats_stop:self.stats_stop.set()
        self.queue.append(('close_after_stats',(p,self.stats_future)))
        self.load_pending.discard(p);self.counts.pop(p,None);self.record_ports.pop(p,None);del self.paths[p]; del self.alias[p];self.record_slots.pop(p,None);self.wire_slots.pop(p,None);self.display_names.pop(p,None);self.verified_display.pop(p,None);self.formats.pop(p,None);self.run_ids.pop(p,None);self.wired.pop(p,None)
        if self.preview.primary==p:self.preview.primary=None;self.preview.fresh=False
        self.tree_busy=True
        for i in reversed(range(len(self.keys))):
            if self.keys[i][0]==p:
                self.table.removeRow(i); del self.keys[i]
        self.tree_busy=False; self.rebuild()
        if not self.paths:
            self.path_label.setPath('')
            if self.configured_ports:self.configure_ports(self.configured_ports)
            else:self.set_stage('就绪',False)
        else:self.path_label.setPath(next(iter(self.paths)),'记录：')
        if self.calc_dialog is not None:self.fill_calc_list()

    def open_full_history(self):
        p=self.preview.primary
        if not self.owned or p not in self.paths:return
        h=ScopeWindow([p],history=True);h.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);self.history_windows.append(h)
        h.destroyed.connect(lambda *_:self.history_windows.remove(h) if h in self.history_windows else None)
        h.show();return h
    def bind_wire_names(self,p,res):
        self.wire_slots[p]=res[7];self.run_ids[p]=res[8];self.verified_display[p]=set(res[9]);self.formats[p]=res[10]
        # A display name belongs only to this exact compiled port & component.
        # Run/FFT/stats/export still address the canonical original channel key.
        self.display_names[p]={ch:k[2] for k,ch in res[7].items() if res[5].get(k)!=ch}
    def refresh_attested_captions(self,p):
        # Older captures may have placeholder displayNames. Only an exact
        # positively-attested current source group with one label per compiled
        # scalar can repair captions; never promote the raw fallback block name.
        flags=self.preview.attested(p)
        if flags is None:return
        shifts={}
        for port,labels in enumerate(self.preview.spec,1):
            if port>len(flags) or not flags[port-1] or not labels:continue
            compiled=[(k,ch) for k,ch in self.wire_slots.get(p,{}).items() if k[0]==port]
            if len(compiled)!=len(labels):continue
            for k,ch in compiled:
                label=labels[k[1]-1];previous=self.default_name(p,ch)
                if automatic_placeholder(previous,port,k[1]) and not automatic_placeholder(label):
                    self.display_names[p][ch]=label;self.verified_display[p].add(ch);shifts[ch]=(previous,label)
        if not shifts:return
        self.tree_busy=True
        try:
            for i,(path,ch) in enumerate(self.keys):
                if path==p and ch in shifts and self.table.item(i,0).text()==shifts[ch][0]:
                    self.table.item(i,0).setText(shifts[ch][1])
        finally:self.tree_busy=False
    def default_name(self,p,ch):
        return self.display_names.get(p,{}).get(ch,ch) if self.owned and p==self.preview.primary else ch
    def channel_tooltip(self,p,ch):
        dt,shape,c,rounded=self.formats.get(p,{}).get(ch,('',(),False,False))
        details=[]
        if dt and dt!='unknown':details.append(dt)
        if shape:details.append('原输入形状 '+ '×'.join(map(str,shape))+'（列优先逐元素）')
        if c:details.append('复数量的独立实部/虚部实数曲线')
        if rounded:details.append('物理值按 binary64 舍入，非位精确原码')
        if p in self.calc_meta:details.append(self.calc_meta[p]['explain'])
        return str(ch)+('\n'+' · '.join(details) if details else '')
    def restored_caption(self,p,ch,stored):
        default=self.default_name(p,ch)
        if stored==ch:return default
        if self.owned and p==self.preview.primary and automatic_placeholder(stored) and ch in self.verified_display.get(p,set()):
            slot=next((k for k,v in self.wire_slots.get(p,{}).items() if v==ch),None)
            if slot and automatic_placeholder(stored,slot[0],slot[1]):return default
        return stored
    def append_channel_rows(self,p,channels):
        self.tree_busy=True;positions={c:i+1 for i,c in enumerate(self.paths[p])}
        for i,ch in enumerate(channels):
            row=self.table.rowCount(); self.table.insertRow(row); self.keys.append((p,ch))
            name=W.QTableWidgetItem(self.default_name(p,ch)); name.setToolTip(self.channel_tooltip(p,ch))
            name.setFlags(name.flags()|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsEditable)
            name.setCheckState(Qt.CheckState.Checked)
            name.setForeground(QtGui.QColor(COLORS[row%len(COLORS)]))
            rec=W.QTableWidgetItem(self.alias[p]); rec.setToolTip(p); rec.setFlags(rec.flags()&~Qt.ItemFlag.ItemIsEditable)
            for j,item in enumerate((name,rec,W.QTableWidgetItem(str(positions[ch])))):
                self.table.setItem(row,j,item)
        self.tree_busy=False
    def reconcile_current(self,p):
        # Actual connections, not the source file's old channel roster, drive
        # every UI consumer. The immutable recording and comparison files stay intact.
        slots=self.record_slots[p];desired=self.preview.measured(p,slots.values());keep=set(desired)
        self.prune_calculations(p,keep)
        prev=set(self.paths[p]);self.paths[p]=desired;self.tree_busy=True
        try:
            for i in reversed(range(len(self.keys))):
                path,ch=self.keys[i]
                if path==p and ch not in keep:
                    self.table.removeRow(i);del self.keys[i];self.styles.pop((p,ch),None);self.axis_y.pop((p,ch),None)
        finally:self.tree_busy=False
        self.append_channel_rows(p,[ch for ch in desired if ch not in prev])
        if self.stats_stop:self.stats_stop.set()
        self.rebuild()
        if self.calc_dialog is not None:self.fill_calc_list()
        if self.stats_dialog:self.stats_table.setRowCount(0)
        if self.preview.prefs:self.preview.transfer(p)
    def add_rows(self,p,channels):
        first=not self.paths
        if p==self.preview.primary:self.refresh_attested_captions(p)
        self.paths[p]=self.preview.measured(p,channels)
        if p in self.derived_paths:
            self.alias[p]=self.calc_meta[p]['alias']
        else:
            n=1
            while f'R{n}' in self.alias.values():n+=1
            self.alias[p]=f'R{n}'
        self.calc_epochs[p]=object()
        self.append_channel_rows(p,self.paths[p])
        if first and self.auto_follow and not (Path(p)/'done').is_file(): self.follow.setChecked(True)
        if p not in self.derived_paths:self.fit_pending=not self.follow.isChecked()
        self.error_paused=False;self.rebuild()
        if first:
            self.model_restore(p)
            if not self.history:ux.restore(self,p)
            if self.owned and self.preview.primary==p:self.preview.transfer(p)
        self.follow.setEnabled(True)
        if p not in self.derived_paths:self.last_dir=str(Path(p).parent)
        if self.calc_dialog is not None:self.fill_calc_list()
        self.statusBar().clearMessage()
        if p not in self.derived_paths:self.path_label.setPath(p,'记录：')

    def item_changed(self,item):
        if not self.tree_busy and item.column() in (0,2):self.rebuild();self.commit_layout()

    def visible(self):
        return [(i,k,self.table.item(i,2).text().strip() or '1') for i,k in enumerate(self.keys)
                if self.table.item(i,0).checkState()==Qt.CheckState.Checked]

    def invalidate(self,*_):
        self.rev+=1; self.dirty=True

    def follow_changed(self,on):
        if not self.sync_guard:self.remote_leader=False
        if on:
            # Existing layouts provide a startup width only until there is an
            # actual rendered time interval. Later manual enables use the view.
            if not self.applying_layout and self.plots and any(b is not None for b in self.bounds.values()):
                lo,hi=self._xlim()
                if math.isfinite(hi-lo) and hi>lo:self.span.setValue(hi-lo)
            self.fit_pending=False
        self.invalidate()

    def save_view(self):
        if not self.history:ux.store(self)
    def model_restore(self,p):
        if self.opening:return
        self.model_primary=p
        if self.history or self.model_suspended:return
        for name in (('layout.current.json','layout.initial.json') if (self.owned or not self.peer_controller.source()[0]) and (Path(p)/'layout.enabled').is_file() else ('fastscope.layout.json','layout.current.json','layout.initial.json')):
            path=Path(p)/name
            try:
                if not path.is_file() or path.is_symlink() or path.stat().st_size>1048576:continue
                self.restoring=True
                self.apply_layout(json.loads(path.read_text(encoding='utf-8-sig')))
                self.model_x_seed=self.cursors.isChecked() and not self.restored_cursor
                return
            except (ValueError,TypeError,KeyError,IndexError,OSError) as e:
                self.statusBar().showMessage('忽略无效的作用域布局：'+str(e))
            finally:self.restoring=False

    def schedule_layout(self,*_):
        if self.history:return
        if not self.paths and self.preview.directory and not self.restoring and not self.applying_layout:self.layout_timer.start();return
        if (not self.restoring and not self.model_suspended and self.model_primary and
                (set(self.paths)-self.derived_paths)=={self.model_primary} and not self.opening):
            self.layout_timer.start()

    def flush_layout(self):
        if not self.layout_timer.isActive() and not self.sender() is self.layout_timer:return
        self.layout_timer.stop()
        if not self.paths:self.preview.persist();return
        if self.restoring or self.model_suspended or not self.model_primary or (set(self.paths)-self.derived_paths)!={self.model_primary}:return
        path=Path(self.model_primary)
        # An independent archived viewer must never write MATLAB's owner bridge.
        owner_layout=(self.owned or not self.peer_controller.source()[0]) and (path/'layout.enabled').is_file()
        target=path/('layout.current.json' if owner_layout else 'fastscope.layout.json')
        if target.is_symlink():return
        if target.exists():
            try:
                if target.stat().st_size>1048576 or json.loads(target.read_text(encoding='utf-8-sig')).get('format')!='FastScopeLayout1':return
            except (AttributeError,OSError,ValueError):return
        tmp=None
        try:
            data=json.dumps(self.layout_data(model=True),ensure_ascii=False,separators=(',',':')).encode('utf-8')
            if len(data)>1048576:raise ValueError('布局超过 1 MiB')
            with tempfile.NamedTemporaryFile(dir=path,prefix='.fastscope-layout-',delete=False) as f:
                tmp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,target)
        except (OSError,ValueError) as e:self.statusBar().showMessage('作用域布局保存失败：'+str(e))
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)

    def set_background(self,color):
        q=QtGui.QColor(color)
        if not q.isValid():raise ValueError('无效的背景色')
        self.background=q.name()
        self.style_plots();self.schedule_layout()

    def choose_background(self):
        q=W.QColorDialog.getColor(QtGui.QColor(self.background),self,'波形背景颜色')
        if q.isValid():self.set_background(q)

    def style_plots(self):
        # Cosmetic foreground writes must not trigger itemChanged → rebuild recursively.
        signal_blocker=QtCore.QSignalBlocker(self.table)
        bg=QtGui.QColor(self.background);light=bg.lightnessF()>.50
        fx='#172333' if light else '#f3f6fa'
        palette=('#005484','#964400','#22652f','#a11451','#512a9a','#735800','#126760','#953423') if light else COLORS
        def contrast(col):
            # Contrast against the selected background, including mid-grey/custom colors.
            def luminance(q):
                c=[q.redF(),q.greenF(),q.blueF()]
                return sum(w*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for w,x in zip((.2126,.7152,.0722),c))
            lb=luminance(bg);q=QtGui.QColor(col)
            for _ in range(14):
                lc=luminance(q)
                if (max(lc,lb)+.05)/(min(lc,lb)+.05)>=3.0:break
                if lb>.179:q=q.darker(125)
                else:q=QtGui.QColor.fromRgbF(*[x+(1-x)*.24 for x in (q.redF(),q.greenF(),q.blueF())])
            return q
        fg=contrast(fx);pens=[contrast(c) for c in palette]
        for canvas in [self.graphics]+[f.widget for f in self.windows]+self.result_windows:canvas.setBackground(bg)
        plist=list(self.plots)+[w.getPlotItem() for w in self.result_windows]
        for p in plist:
            for axis in ('bottom','left','top','right'):
                a=p.getAxis(axis);a.setPen(fg);a.setTextPen(fg);a.setTickPen(fg)
                a.setLabel(text=a.labelText,units=a.labelUnits,unitPrefix=a.labelUnitPrefix,color=fg.name())
            if p.legend:
                p.legend.setLabelTextColor(fg);p.legend.setBrush(pg.mkBrush(bg))
            if p.titleLabel.text:p.titleLabel.setText(p.titleLabel.text,color=fg.name())
            bcol=contrast('#006cab' if light else '#57e8ff')
            pen=pg.mkPen(bcol,width=2);pen.setCosmetic(True)
            vb=p.getViewBox();vb.band.setPen(pen)
            fill=QtGui.QColor(bcol);fill.setAlpha(64);vb.band.setBrush(pg.mkBrush(fill))
        for key,curve in self.curves.items():
            s=ui.style(self.styles.get(key));color=s['color'] or pens[self.keys.index(key)%len(pens)]
            curve.setOpacity(s['opacity']/100)
            curve.setPen(pg.mkPen(color,width=s['width'],style=ui.PENS[s['pen']]))
            if key in self.markers:
                self.markers[key].setOpacity(s['opacity']/100);self.markers[key].setPen(pg.mkPen(color));self.markers[key].setBrush(pg.mkBrush(color))
        for win in self.result_windows:
            for curve in win.getPlotItem().listDataItems():curve.setPen(pg.mkPen(pens[0]))
        for lines,horizontal in [(g,False) for g in self.lines]+[(pair,True) for _,pair in self.y_pairs.values()]:
            for i,h in enumerate(lines):
                c=contrast((('#126749','#974126') if horizontal else ('#805b00','#7e2683'))[i] if light else
                           (('#83f3ae','#ffb57d') if horizontal else ('#fff170','#ee87ff'))[i])
                h.setPen(pg.mkPen(c,style=Qt.PenStyle.DashLine if horizontal else Qt.PenStyle.SolidLine))
                h.setHoverPen(pg.mkPen(c,width=2));h.label.setColor(c);h.label.fill=pg.mkBrush(bg)
                h.setCursor(Qt.CursorShape.ArrowCursor);h.label.setCursor(Qt.CursorShape.ArrowCursor)
        for row in range(self.table.rowCount()):
            base=self.table.palette().color(QtGui.QPalette.ColorRole.Base)
            col=('#005484','#964400','#22652f','#a11451','#512a9a','#735800','#126760','#953423') if base.lightnessF()>.5 else COLORS
            self.table.item(row,0).setForeground(QtGui.QColor(col[row%len(col)]))

    def capture_rect(self,p):
        view=p.scene().views()[0]
        # Main docked panes live in a scroll area. Its viewport is the actual
        # clipping boundary and excludes both scroll bars: copy EXACTLY what
        # was visible, including a partial edge row if the user scrolled there.
        vp=self.scroll.viewport() if view is self.graphics else view.viewport()
        return vp,vp.rect()
    def copy_plot(self,p):
        # Grab actual painted widget pixels (including axis text/overlays/legend)
        # rather than independently rendering a single QGraphicsItem on a new scene.
        vp,rect=self.capture_rect(p)
        if rect.isEmpty():return
        if self.copy_toast is not None:self.copy_toast.hide()
        image=vp.grab(rect).toImage()
        if image.isNull():self.statusBar().showMessage('未能读取当前波形区');return
        W.QApplication.clipboard().setImage(image,QtGui.QClipboard.Mode.Clipboard)
        self.statusBar().showMessage(f'已复制当前可见波形区（{image.width()} × {image.height()}）',1800)
        if self.copy_toast is not None:self.copy_toast.deleteLater()
        toast=W.QLabel('波形已复制',vp);self.copy_toast=toast
        toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);toast.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        toast.setStyleSheet('background:rgba(30,42,52,230);color:white;border:1px solid #99b3c6;border-radius:6px;padding:8px 14px;')
        toast.adjustSize();toast.move(rect.center()-toast.rect().center());toast.show();toast.raise_()
        effect=W.QGraphicsOpacityEffect(toast);toast.setGraphicsEffect(effect)
        fade=QtCore.QPropertyAnimation(effect,b'opacity',toast);fade.setDuration(1150);fade.setStartValue(1.0);fade.setKeyValueAt(.75,1.0);fade.setEndValue(0.)
        toast.destroyed.connect(lambda *_:setattr(self,'copy_toast',None) if self.copy_toast is toast else None)
        fade.finished.connect(toast.hide);fade.start()
    def focus_plot(self,window):
        focus=W.QApplication.focusWidget()
        for p in self.plots+[w.getPlotItem() for w in self.result_windows]:
            views=p.scene().views()
            if not views:continue
            v=views[0]
            if v.window() is not window or focus is None or not (focus is v or v.isAncestorOf(focus)):continue
            if p is self.last_plot:return p
            if p.sceneBoundingRect().contains(v.mapToScene(v.viewport().mapFromGlobal(QtGui.QCursor.pos()))):return p
            if p.getViewBox().hasFocus():return p
        return None

    def decorate_plot(self,p,result=False):
        p.hideButtons();p.setMenuEnabled(False,enableViewBoxMenu=None);vb=p.getViewBox();menu=vb.menu
        if not result:
            # Native numeric range entries don't emit sigRangeChangedManually.
            # Listen after pg has committed the range, not during normal live data refresh.
            def numeric(i):
                self.manual();self.rehome(i==0,[p] if i==1 else [])
            for i,ctrl in enumerate(menu.ctrl):
                for entry in (ctrl.minText,ctrl.maxText):entry.editingFinished.connect(lambda n=i:numeric(n))
            def view_all(_checked=False):
                self.manual();self.rehome(True,[p])
            menu.viewAll.triggered.connect(view_all)
        first=menu.actions()[0] if menu.actions() else None
        def common(title,fn,check=None):
            a=QtGui.QAction(title,menu);a.triggered.connect(lambda _=False:fn())
            if check is not None:
                a.setCheckable(True);menu.aboutToShow.connect(lambda:a.setChecked(check.isChecked()))
            menu.insertAction(first,a);return a
        common('复制可见波形区\tCtrl+C',lambda:self.copy_plot(p))
        common('显示全图\tF / Home',vb.autoRange if result else self.fit_all)
        if not result:
            from . import h22_order
            h22_order.plot_menu(self,menu,first,p)
            common('X 轴属性…',lambda:ux.axis_dialog(self,p,True));common('Y 轴属性…',lambda:ux.axis_dialog(self,p,False))
            common('FFT 分析…',lambda:self.request_analysis('fft'))
            common('全时段（仅时间轴）\tH',self.full_time);common('刷新快照一次\tF5',self.refresh_once)
            common('自动 Y（当前时间窗）\tV',self.auto_y)
            common('X 游标及瞬时值\tX',self.cursors.toggle,self.cursors)
            common('Y 游标\tY',self.y_cursors.toggle,self.y_cursors)
            common('区间统计\tM',self.measure)
            common('实时跟随\tSpace',self.follow.toggle,self.follow)
            common('波形计算器…',self.open_calc)
        sub=W.QMenu('波形背景',menu); menu.insertMenu(first,sub)
        for label,color in (('深色（默认）','#18212b'),('浅色','#f5f7fa')):
            sub.addAction(label,lambda checked=False,col=color:self.set_background(col))
        sub.addAction('自定义颜色…',self.choose_background)
        common('鼠标与快捷键…',self.show_help)
        menu.insertSeparator(first)

    def open_calc(self):
        if self.calc_dialog is None:
            dlg=W.QDialog(self);dlg.setWindowTitle('波形计算器');dlg.resize(580,460)
            self.calc_dialog=dlg;lay=W.QVBoxLayout(dlg)
            self.calc_filter=W.QLineEdit();self.calc_filter.setPlaceholderText('查找信号名、记录或 S 编号');lay.addWidget(self.calc_filter)
            self.calc_list=W.QListWidget();lay.addWidget(self.calc_list,1)
            self.calc_expr=W.QLineEdit();self.calc_expr.setPlaceholderText('例如 S1 * S2 或 rms(S1)；双击信号插入编号');lay.addWidget(self.calc_expr)
            row=W.QHBoxLayout();lay.addLayout(row)
            for tok in ('+','-','*','/','avg(','rms(','integral(','frequency(',')'):
                btn=W.QPushButton(tok);btn.clicked.connect(lambda _=False,t=tok:self.calc_expr.insert(t));row.addWidget(btn)
            self.calc_name=W.QLineEdit();self.calc_name.setPlaceholderText('新波形名称（可选）');lay.addWidget(self.calc_name)
            self.calc_align=W.QComboBox();self.calc_align.addItems(['异采样率：线性插值','异采样率：前值保持']);lay.addWidget(self.calc_align)
            self.calc_range=W.QComboBox();self.calc_range.addItems(['完整当前快照（默认）','仅 X 双游标区间','仅当前视窗']);lay.addWidget(self.calc_range)
            lay.addWidget(W.QLabel('按表达式首个信号的原始时间采样，仅计算共同区间，不外推。\n按原始数据分块计算，不降采样。进度按当前步骤显示，可随时取消。'))
            self.calc_do=W.QPushButton('计算 / 添加结果');lay.addWidget(self.calc_do)
            self.calc_out=W.QLabel();self.calc_out.setTextFormat(Qt.TextFormat.PlainText);self.calc_out.setWordWrap(True);lay.addWidget(self.calc_out)
            from .h25_calc_ui import Panel
            self.calc_panel=Panel(self,lay)
            self.calc_filter.textChanged.connect(self.fill_calc_list)
            self.calc_list.itemDoubleClicked.connect(lambda it:self.calc_expr.insert(it.data(Qt.ItemDataRole.UserRole)))
            self.calc_do.clicked.connect(self.start_calc);self.calc_expr.returnPressed.connect(self.start_calc)
        self.fill_calc_list();self.calc_dialog.show();self.calc_dialog.raise_();self.calc_expr.setFocus()

    def fill_calc_list(self,*_):
        if self.calc_dialog is None:return
        term=self.calc_filter.text().strip().casefold();self.calc_list.clear()
        for k in self.keys:
            if k not in self.calc_ids:self.calc_ids[k]=f'S{self.calc_next}';self.calc_next+=1
        self.calc_codes={self.calc_ids[k]:k for k in self.keys}
        for code,key in self.calc_codes.items():
            title=f'{code}   {self.label(key)}'
            if term and term not in title.casefold():continue
            item=W.QListWidgetItem(title);item.setData(Qt.ItemDataRole.UserRole,code);self.calc_list.addItem(item)

    def start_calc(self):
        if not self.calc_do.isEnabled():return
        expr=self.calc_expr.text().strip()
        if not expr or not self.keys:self.calc_out.setText('请输入表达式并打开至少一条记录。');return
        from .calculator import _parse
        try:_,tokens=_parse(expr,self.calc_codes)
        except ValueError as e:self.calc_out.setText(str(e));return
        idx=self.calc_range.currentIndex();lo=hi=None
        if idx==1 and not self.cursors.isChecked():
            self.calc_out.setText('请先开启 X 双游标，或选择完整当前快照。');return
        if idx:lo,hi=sorted(self.cursor if idx==1 else self._xlim())
        refs={s:self.calc_codes[s] for s in tokens}
        self.calc_pending=(refs.copy(),{p:self.calc_epochs[p] for p,ch in refs.values()},self.calc_range.currentText())
        ticket=self.calc_panel.begin(refs,self.counts,self.bounds,None if not idx else (lo,hi))
        self.calc_do.setEnabled(False);self.calc_out.setText('正在读取原始采样并计算…')
        self.queue.append(('calculate',(expr,refs,lo,hi,self.calc_name.text().strip() or expr,
                                        ('linear','zoh')[self.calc_align.currentIndex()],ticket)))

    def finish_calc(self,res,args):
        ticket=self.calc_panel.end()
        refs,epochs,mode=self.calc_pending;self.calc_pending=None
        if ticket and ticket.cancelled.is_set():
            if isinstance(res,str):self.queue.append(('close',(res,)))
            self.calc_out.setText('已取消计算；没有添加部分结果。');return
        if not all(self.calc_epochs.get(p) is v for p,v in epochs.items()) or not all(k in self.keys for k in refs.values()):
            if isinstance(res,str):self.queue.append(('close',(res,)))
            self.calc_out.setText('来源通道已更改，计算结果已丢弃。');return
        if not isinstance(res,str):
            self.calc_out.setText(args[0]+' = '+number(res));return
        keys=list(refs.values());roots=[]
        labels={}
        for code,k in refs.items():
            for source in self.calc_meta.get(k[0],{}).get('roots',[k[0]]):
                if source not in roots:roots.append(source)
            labels[code]=self.label(k)
        self.calc_serial+=1
        alias='计算'+str(self.calc_serial)+' ['+' / '.join(self.alias[p] for p in roots)+']'
        self.calc_meta[res]=dict(roots=roots,keys=keys,alias=alias,
            explain=alias+' · '+args[0]+'\n'+'；'.join(s+' = '+n for s,n in labels.items())+'\n'+mode)
        self.open_run(res,derived=True);self.calc_out.setText('已添加计算波形：'+args[4]+'（'+alias+'）')

    def show_help(self):
        W.QMessageBox.information(self,'鼠标与快捷键',
            '左键拖动：平移；滚轮：滚动子图；Ctrl 或 Alt + 滚轮：缩放。双击坐标轴设置范围。\n'
            '右键拖动：图内按当前框选工具缩放；横轴仅 X，纵轴仅 Y。数字 1/2/3 切换横向/纵向/矩形。\n'
            'H：全时段（仅 X）   V：当前时间窗自动 Y   F / Home：全图（时间与幅值）   Esc：取消框选   Space：实时跟随\n'
            '← / →：向早 / 晚平移当前时间窗的 10%，可长按；Space 按当前窗口宽度跟随。\n'
            'X / Y：切换对应双游标   M：区间统计\n'
            'Ctrl+C：复制当前窗口的波形图   Ctrl+O：打开记录   F5：刷新快照一次   Delete：移除选中记录\n'
            '在文字和数值输入框中，字母、空格等按键保留正常输入。')

    def eventFilter(self,obj,ev):
        if ux.route(self,obj,ev):return True
        # One handler across the main window, detached channels and analysis views.
        # Do not absorb keystrokes in unrelated windows, native dialogs or editors.
        if ev.type()==QtCore.QEvent.Type.MouseButtonPress and isinstance(obj,W.QWidget):
            for p in self.plots+[w.getPlotItem() for w in self.result_windows]:
                views=p.scene().views()
                if views and obj is views[0].viewport() and p.sceneBoundingRect().contains(views[0].mapToScene(ev.position().toPoint())):
                    self.last_plot=p;break
        if ev.type()==QtCore.QEvent.Type.WindowDeactivate and obj is self:self.flush_layout()
        if ev.type()!=QtCore.QEvent.Type.KeyPress or not isinstance(obj,W.QWidget):return False
        window=obj.window()
        if window is not self and window not in self.windows and window not in self.result_windows:return False
        app=W.QApplication.instance()
        if app.activeModalWidget() or app.activePopupWidget():return False
        k=ev.key();m=ev.modifiers()
        focus=app.focusWidget()
        if isinstance(focus,(W.QLineEdit,W.QTextEdit,W.QPlainTextEdit,W.QAbstractSpinBox)) or self.table.state()==W.QAbstractItemView.State.EditingState:return False
        if m==Qt.KeyboardModifier.ControlModifier:
            if k==Qt.Key.Key_C:
                p=controls.copy_target(self,window,focus)
                if p is None:return False
                self.copy_plot(p);ev.accept();return True
            fn=self.choose_run if k==Qt.Key.Key_O else None
            if fn:
                if not ev.isAutoRepeat():fn()
                ev.accept();return True
            return False
        if m!=Qt.KeyboardModifier.NoModifier:return False
        if k==Qt.Key.Key_Space and isinstance(focus,(W.QAbstractButton,W.QComboBox)):return False
        if k in (Qt.Key.Key_Left,Qt.Key.Key_Right):
            if window in self.result_windows:return False
            for widget in (focus,obj):
                if isinstance(widget,(W.QAbstractItemView,W.QComboBox,W.QAbstractButton,W.QAbstractSlider)):return False
                if widget and any(v.isAncestorOf(widget) for v in (self.tree,self.points,self.mode)):return False
            self.pan_time(-1 if k==Qt.Key.Key_Left else 1);ev.accept();return True
        if k==Qt.Key.Key_Escape:
            vbs=[p.getViewBox() for p in self.plots]+[w.getViewBox() for w in self.result_windows]
            active=[v for v in vbs if v.dragging]
            if not active:return False
            for v in active:v.cancel_selection()
        elif k in (Qt.Key.Key_F,Qt.Key.Key_Home):
            if window in self.result_windows:window.getViewBox().autoRange()
            else:self.fit_all()
        elif k in (Qt.Key.Key_1,Qt.Key.Key_2,Qt.Key.Key_3) and window not in self.result_windows:
            self.arm_zoom((Qt.Key.Key_1,Qt.Key.Key_2,Qt.Key.Key_3).index(k))
        elif k==Qt.Key.Key_V and window not in self.result_windows:self.auto_y()
        elif k in (Qt.Key.Key_H,Qt.Key.Key_F5) and window not in self.result_windows:
            if not ev.isAutoRepeat():(self.full_time if k==Qt.Key.Key_H else self.refresh_once)()
        elif k==Qt.Key.Key_Delete:
            if window is not self or not (focus is self.tree or (focus and self.tree.isAncestorOf(focus))) or self.tree.state()==W.QAbstractItemView.State.EditingState:return False
            if ev.isAutoRepeat() or not controls.remove_selected_record(self):return False
        elif k in (Qt.Key.Key_X,Qt.Key.Key_Y,Qt.Key.Key_M,Qt.Key.Key_Space):
            if window in self.result_windows:return False
            if not ev.isAutoRepeat():
                if k==Qt.Key.Key_X:self.cursors.toggle()
                elif k==Qt.Key.Key_Y:self.y_cursors.toggle()
                elif k==Qt.Key.Key_M:self.measure()
                else:self.follow.toggle()
        else:return False
        ev.accept();return True

    def pan_time(self,direction):
        if not self.plots:return
        lo,hi=self._xlim();width=hi-lo
        if not math.isfinite(width) or width<=0:return
        available=[b for path,b in self.bounds.items() if path in self.paths and b is not None]
        if not available:return
        self.manual()
        start=min(b[0] for b in available);end=max(b[1] for b in available)
        if end-start<=width:return
        new=max(start,min(end-width,lo+(width*.10 if direction>0 else -width*.10)))
        if new==lo:return
        for p in self.plots:p.getViewBox().disableAutoRange(axis=pg.ViewBox.YAxis)
        self.plots[0].setXRange(new,new+width,padding=0);self.rehome(True,[])
    def arm_zoom(self,axis):
        self.zoom_mode=axis;self.zoom_actions[axis].setChecked(True)
        for p in self.plots:p.getViewBox().zoom_mode=axis
        self.statusBar().showMessage(('横向','纵向','矩形')[axis]+'框选：在波形内按住右键拖动。左键仍为平移。')
    def align_axes(self):
        if self.closing_event.is_set():return
        axes=[p.getAxis('left') for p in self.plots]
        if not axes:return
        width=max(56,math.ceil(max(a.textWidth+a.style['tickTextOffset'][0]+max(0,a.style['tickLength'])+
                                  (a.label.boundingRect().height()*.8 if a.label.isVisible() else 0)+3 for a in axes)))
        for a in axes:
            if a.fixedWidth!=width:a.setWidth(width)
    @staticmethod
    def moved_into(values,limits):
        lo,hi=limits
        if not math.isfinite(hi-lo) or hi<=lo:return list(values)
        out=list(values);inside=[lo<=v<=hi for v in out]
        for i in range(2):
            if inside[i]:continue
            v=lo+(hi-lo)*((1+i)/3.)
            if inside[1-i] and abs(out[1-i]-v)<(hi-lo)*.12:
                v=lo+(hi-lo)*(.75 if out[1-i]<(lo+hi)*.5 else .25)
            out[i]=v
        return out
    def rehome(self,x=True,plots=None):
        if x and self.cursors.isChecked() and self.plots:
            vals=self.moved_into(self.cursor,self._xlim())
            if vals!=self.cursor:
                self.cursor_busy=True
                try:
                    self.cursor=vals
                    for pair in self.lines:
                        for i,h in enumerate(pair):h.setValue(vals[i])
                finally:self.cursor_busy=False
                self.measure_rev+=1;self.cursor_summary();self.request_cursor_read();self.schedule_stats()
        if self.y_cursors.isChecked():
            for key,(plot,lines) in self.y_pairs.items():
                if plots is not None and plot not in plots:continue
                old=[h.value() for h in lines];vals=self.moved_into(old,plot.viewRange()[1])
                if old==vals:continue
                self.y_busy=True
                try:
                    for h,v in zip(lines,vals):h.setValue(v)
                finally:self.y_busy=False
                self.y_moved(key,report=False)
    def auto_y(self):
        if not self.curves:return
        self.y_ticket+=1;self.queue=deque(q for q in self.queue if q[0]!='auto_y')
        self.queue.append(('auto_y',(self.y_ticket,tuple(self.curves),self._xlim(),{k:self.channel_mode(k) for k in self.curves})))
    def apply_y(self,values):
        groups={}
        for k,(lo,hi) in values.items():
            p=self.plots_by_key.get(k)
            if p is not None:
                a,b=groups.get(p,(lo,hi));groups[p]=(min(a,lo),max(b,hi))
        for p,(lo,hi) in groups.items():
            pad=max(abs(lo)*.05,1e-9) if lo==hi else (hi-lo)*.05
            if math.isfinite(lo-pad) and math.isfinite(hi+pad):p.setYRange(lo-pad,hi+pad,padding=0)
        self.rehome(False,groups)
    def channel_mode(self,k):
        manual=ui.style(self.styles.get(k))['mode']
        return manual if manual!='auto' else self.hints.get(k,'auto')
    def paint_curve(self,k,x,y,edges):
        left,right,kind=edges;s=ui.style(self.styles.get(k));stop=len(x)-right
        if k in self.markers:
            stride=max(1,math.ceil((stop-left)/300));self.markers[k].setData(x=x[left:stop:stride],y=y[left:stop:stride],symbol=ui.MARKS[s['marker']],size=5)
        # Only a real singleton, never a synthetic viewport endpoint, gets
        # an implicit marker. A one-point line otherwise has no visible ink.
        singleton=len(x)>0 and np.isfinite(y).sum()==1 and np.isfinite(y[left:stop]).any()
        if kind=='zoh' and len(x)>1:x,y=np.repeat(x,2)[1:],np.repeat(y,2)[:-1]
        curve=self.curves[k];pen=curve.opts['pen']
        curve.setData(x,y,connect='finite',symbol='o' if singleton and k not in self.markers else None,symbolSize=6,symbolPen=pen,symbolBrush=pen.color())

    def full_time(self):
        self.fit_cursor="x"
        for plot in self.plots:plot.getViewBox().disableAutoRange(axis=pg.ViewBox.YAxis)
        self.follow.setChecked(False);self.fit_pending=True;self.invalidate()
    def fit_all(self):
        self.fit_cursor="xy"
        for plot in self.plots:
            vb=plot.getViewBox();vb.cancel_selection()
            vb.enableAutoRange(axis=pg.ViewBox.YAxis,enable=True)
        self.error_paused=False
        self.follow.setChecked(False); self.fit_pending=True; self.invalidate()

    def manual(self,*_):
        self.fit_cursor=None
        if self.follow.isChecked(): self.follow.setChecked(False)
        self.fit_pending=False
        self.invalidate()

    def _xlim(self):
        return tuple(self.plots[0].viewRange()[0]) if self.plots else (0.,1.)

    def rebuild(self,*_):
        from . import h22_order
        self.group_plots={};self.group_drop=None
        mx.note_drop(self)
        self.display_issue='';self.y_ticket+=1
        prior=self._xlim() if self.plots else None
        self.range_busy=True; self.rev+=1; self.measure_rev+=1
        old=self.windows
        self.windows=[]
        self.y_pairs={};self.y_pending=set()
        for win in old:
            win.close(); win.deleteLater()
        self.cursor_drag=None;self.last_plot=None;self.graphics.clear(); self.plots=[]; self.curves={};self.markers={}; self.plots_by_key={}; self.lines=[]
        mode=self.mode.currentIndex(); groups={}
        for row,key,group in self.visible():
            groupid=('叠加' if mode==0 else group if mode==2 else str(row+1))
            groups.setdefault(groupid,[]).append((row,key))
        self.graphics.setMinimumHeight(120 if mode==3 else max(160,145*len(groups)))
        ordered=h22_order.sorted_groups(self,groups) if mode==2 else list(groups.items())
        self.group_edges=(ordered[0][0],ordered[-1][0]) if mode==2 and ordered else (None,None)
        for n,(group,members) in enumerate(ordered):
            if mode==3:
                win=FloatingPlot(); win.resize(840,320)
                win.setWindowTitle('FastScope | '+self.label(members[0][1]))
                self.windows.append(win); win.closing.connect(self.floating_closed)
                win.show(); plot=win.getPlotItem()
            else:
                plot=self.graphics.addPlot(row=n,col=0,viewBox=ScopeViewBox(),axisItems={'left':CompactYAxis()})
            if self.plots: plot.setXLink(self.plots[0])
            self.plots.append(plot)
            plot.showGrid(x=True,y=True,alpha=.2)
            plot.setLabel('bottom','时间',units='s')
            vb=plot.getViewBox()
            self.decorate_plot(plot);vb.resetRequested.connect(self.fit_all);vb.zoom_mode=self.zoom_mode
            vb.rangeCommitted.connect(lambda x,y,p=plot:self.rehome(x,[p] if y else []))
            plot.getAxis('left').widthChanged.connect(self.axis_timer.start)
            vb.enableAutoRange(axis=pg.ViewBox.XAxis,enable=False)
            vb.sigRangeChangedManually.connect(self.manual)
            if n==0: vb.sigXRangeChanged.connect(self.range_changed)
            if mode==2:
                plot.setLabel('left','组 '+group);self.group_plots[group]=plot;h22_order.Header(self,plot,group)
            plot.addLegend(offset=(8,0))
            for row,key in members:
                self.plots_by_key[key]=plot
                self.curves[key]=plot.plot(pen=pg.mkPen(COLORS[row%len(COLORS)],width=1),
                                          name=html.escape(self.label(key)),connect='finite',antialias=False)
                if ui.style(self.styles.get(key))['marker']!='无':
                    self.markers[key]=pg.ScatterPlotItem(size=5,pxMode=True);plot.addItem(self.markers[key],ignoreBounds=True)
            pair=[]
            for ix,color in enumerate(('#fff170','#ee87ff')):
                line=pg.InfiniteLine(pos=self.cursor[ix],angle=90,movable=True,pen=pg.mkPen(color),
                                     label='AB'[ix],labelOpts={'position':.84 if ix else .93})
                line.sigPositionChangeFinished.connect(lambda *_:self.schedule_stats(final=True))
                line.sigPositionChanged.connect(lambda item,k=ix:self.cursor_moved(k,item))
                plot.addItem(line,ignoreBounds=True); line.setVisible(self.cursors.isChecked()); pair.append(line)
            self.lines.append(pair)
            group_key=tuple(k for _,k in members)
            yr=plot.viewRange()[1]
            ypos=self.y_saved.get(group_key,(yr[0]+(yr[1]-yr[0])/3,yr[0]+(yr[1]-yr[0])*2/3))
            a,b=ypos;ypair=[]
            for iy,(at,col) in enumerate(zip(ypos,('#83f3ae','#ffb57d'))):
                form='Y-A {value:.6g}' if iy==0 else 'Y-B {value:.6g}   ΔY='+number(b-a)
                h=pg.InfiniteLine(pos=at,angle=0,movable=True,pen=pg.mkPen(col,style=Qt.PenStyle.DashLine),
                                  hoverPen=pg.mkPen(col,width=2),label=form,
                                  labelOpts={'position':.26 if iy==0 else .72,'color':col,'fill':(24,33,43,190)})
                plot.addItem(h,ignoreBounds=True);h.setVisible(self.y_cursors.isChecked());ypair.append(h)
                h.sigPositionChanged.connect(lambda _,key=group_key:self.y_moved(key))
            self.y_pairs[group_key]=(plot,ypair)
            if self.y_cursors.isChecked() and group_key not in self.y_saved:self.y_pending.add(group_key)
        if self.plots and prior:
            self.plots[0].setXRange(*prior,padding=0)
        if not self.plots or mode==3:
            msg=('当前接线尚无对应录波，等待仿真' if self.preview.active() else '当前 Scope 没有已连接信号') if self.owned and self.preview.named and not self.keys else '勾选左侧通道以显示波形'
            self.graphics.addLabel('波形显示在独立窗口中' if self.plots else msg,row=0,col=0)
        self.range_busy=False; self.invalidate();self.request_cursor_read();self.style_plots();ux.sync_axes(self);self.tree.refresh();self.align_axes();self.schedule_layout();self.schedule_stats()

    def label(self,key):
        i=self.keys.index(key)
        return self.alias[key[0]]+' · '+(self.table.item(i,0).text().strip() or str(key[1]))

    def floating_closed(self,win):
        if win not in self.windows: return
        i=self.windows.index(win)
        shown=self.visible()
        if i<len(shown):
            # Defer the rebuild: do not delete a widget inside its own closeEvent.
            key=shown[i][1]
            def hide():
                if key in self.keys: self.table.item(self.keys.index(key),0).setCheckState(Qt.CheckState.Unchecked)
            QtCore.QTimer.singleShot(0,hide)

    def range_changed(self,*_):
        if not self.range_busy:
            if not self.sync_guard:self.sync_local=True
            self.invalidate()

    def show_y_cursors(self,on):
        for key,(plot,lines) in self.y_pairs.items():
            for h in lines:h.setVisible(on)
            if on:
                # Switching on after zoom should always reveal both handles.
                self.y_pending.add(key)
        if on:self.seed_y()
        else:self.y_pending.clear()

    def seed_y(self):
        for key in tuple(self.y_pending):
            plot,lines=self.y_pairs[key]
            if not any(self.curves[k].xData is not None and self.curves[k].xData.size for k in key):continue
            vb=plot.getViewBox();vb.updateAutoRange()
            lo,hi=vb.viewRange()[1]
            self.y_busy=True
            try:
                lines[0].setValue(lo+(hi-lo)/3);lines[1].setValue(lo+2*(hi-lo)/3)
            finally:self.y_busy=False
            self.y_pending.discard(key);self.y_moved(key,report=False)

    def y_moved(self,key,report=True):
        if self.y_busy or key not in self.y_pairs:return
        _,(a,b)=self.y_pairs[key]
        va,vb=float(a.value()),float(b.value());self.y_saved[key]=(va,vb)
        self.y_pending.discard(key)
        b.label.setFormat('Y-B {value:.6g}   ΔY='+number(vb-va))
        if report:
            self.schedule_layout()
            self.statusBar().showMessage(self.label(key[0])+f'   Y-A={number(va)}   Y-B={number(vb)}   ΔY={number(vb-va)}')

    def panel_moved(self,*_):
        if self.readout.isHidden():return
        sizes=self.side_split.sizes();total=sum(sizes)
        if total>0:self.panel_ratio=max(.15,min(.65,sizes[1]/total));self.schedule_layout()
    def size_panel(self):
        total=max(1,self.side_split.height()-self.side_split.handleWidth())
        bot=int(total*self.panel_ratio);self.side_split.setSizes([total-bot,bot])
    def cursor_toggled(self,on):
        if on:
            lo,hi=self._xlim()
            self.cursor=[lo+(hi-lo)*v for v in (.33,.67)]
        self.cursor_busy=True
        for pair in self.lines:
            for i,line in enumerate(pair):
                line.setValue(self.cursor[i]); line.setVisible(on)
        self.cursor_busy=False
        self.cursor_summary()
        if on:mx.note_default(self)
        else:mx.note_drop(self)
        self.readout.setVisible(on)
        if on:self.size_panel()
        self.request_cursor_read();self.schedule_stats()

    def cursor_summary(self):
        a,b=self.cursor
        msg=f'A={number(a)} s   B={number(b)} s   Δt={number(b-a)} s'
        if a!=b: msg+=f'   1/|Δt|={number(1/abs(b-a))} Hz'
        self.statusBar().showMessage(msg)

    def cursor_moved(self,i,line):
        if self.cursor_busy: return
        self.cursor_busy=True; self.cursor[i]=float(line.value()); self.measure_rev+=1
        for pair in self.lines:
            if pair[i] is not line: pair[i].setValue(self.cursor[i])
        self.cursor_busy=False; self.cursor_summary();self.request_cursor_read();self.schedule_stats();self.schedule_layout()

    def request_cursor_read(self):
        self.cursor_rev+=1
        self.cursor_dirty=self.cursors.isChecked()
        if not self.cursor_dirty or not self.keys or self.measure_choices['x']==set():self.points.setRowCount(0)

    def show_cursor_values(self,data,a,b):
        self.readout.setTitle(f'最近采样值  A={number(a)}s  B={number(b)}s')
        self.points.setRowCount(len(data))
        for row,(key,va,vb) in enumerate(data):
            delta=number(vb[1]-va[1]) if va is not None and vb is not None else '—'
            for col,txt in enumerate((self.label(key),number(va[1]) if va is not None else '—',number(vb[1]) if vb is not None else '—',delta)):
                cell=self.points.item(row,col)
                if cell is None:cell=W.QTableWidgetItem();self.points.setItem(row,col,cell)
                cell.setText(txt)
                sample=(va if col==1 else vb) if col in (1,2) else None
                cell.setToolTip('实际原始样本 t='+number(sample[0])+' s' if sample is not None else txt)

    def stats_snapshot(self):
        ks=mx.selected(self,'stats')
        return ks,tuple(self.cursor),self.threshold,tuple(self.channel_mode(k) for k in ks),tuple(self.stat_cols),tuple(self.counts.get(p,()) for p in dict.fromkeys(k[0] for k in ks))
    def schedule_stats(self,final=False):
        if not self.stats_dialog or not self.stats_dialog.isVisible():return
        if not self.cursors.isChecked():
            self.stats_dirty=False
            if self.stats_stop:self.stats_stop.set()
            self.stats_header.setText('X 游标已关闭；开启后继续更新。');self.stats_table.setRowCount(0);self.stats_bar.hide();return
        now=time.monotonic();self.stats_dirty=True
        if self.stats_future is not None and self.stats_key[:-1]!=self.stats_snapshot()[:-1]:self.stats_stop.set()
        if final:self.stats_due=now
        elif not self.stats_due:self.stats_due=max(now+.08,self.stats_next)
        self.stats_hint.setText('正在更新 A/B 区间…');mx.progress_ui(self)
    def stats_tick(self):
        if not self.stats_dialog:return
        visible=self.stats_dialog.isVisible() and self.cursors.isChecked()
        if not visible:
            self.stats_dirty=False;self.stats_due=0.
            if self.stats_stop:self.stats_stop.set()
        now=time.monotonic()
        if self.stats_future is not None:
            if self.stats_future.done():
                f=self.stats_future;self.stats_future=None
                try:
                    rows=f.result()
                    current=self.stats_snapshot() if visible else None
                    if visible and not self.stats_stop.is_set() and self.stats_key[:-1]==current[:-1]:
                        ui.show_stats(self,rows,*self.stats_key[1]);self.stats_hint.setText('随游标自动更新' if rows else '尚未选择信号，点击“选择统计信号…”')
                        self.stats_dirty=self.stats_key!=current;self.stats_due=now if self.stats_dirty else 0.
                except CancelledError:pass
                except Exception as e:
                    if visible:self.stats_hint.setText('统计失败：'+str(e))
            elif self.stats_dirty and now>=self.stats_due and self.stats_key[:-1]!=self.stats_snapshot()[:-1]:
                self.stats_stop.set()
        if visible and self.stats_dirty and now>=self.stats_due and self.stats_future is None:
            self.stats_key=self.stats_snapshot();ks,(a,b),th,modes,_,_=self.stats_key
            self.stats_dirty=False;self.stats_due=0.;self.stats_next=now+.18;self.stats_stop=threading.Event()
            self.stats_meter=mx.Meter()
            self.stats_future=self.stats_executor.submit(interval_job,ks,a,b,th,dict(zip(ks,modes)),self.stats_stop,self.counts.copy(),self.stats_meter)
        mx.progress_ui(self)
    def measure(self):
        if not self.cursors.isChecked():self.cursors.setChecked(True)
        if not self.keys:return
        ui.prepare_stats(self);self.stats_dialog.show();self.stats_dialog.raise_()
        self.schedule_stats(final=True)
    def request_analysis(self,kind):
        if kind=='fft':
            config=ux.fft_dialog(self)
            if config:
                key,a,b,opt=config;self.queue.append(('analyze',(kind,key,a,b,None,opt)))
                self.info.setPlainText('正在计算 FFT：'+self.label(key))
            return
        i=self.table.currentRow()
        if i<0:
            self.info.setPlainText('先单击左侧的目标通道，再选择分析或导出操作。')
            return
        key=self.keys[i]; other=option=None
        a,b=sorted(self.cursor if self.cursors.isChecked() else self._xlim())
        if kind=='frequency':
            text,ok=W.QInputDialog.getText(self,'设置测频阈值','阈值（留空使用选区最大/最小值的中点）')
            if not ok:return
            if text.strip():
                try:
                    option=float(text)
                    if not math.isfinite(option):raise ValueError()
                except ValueError:
                    self.info.setPlainText('阈值须为有限实数。');return
        if kind=='csv':
            option,_=W.QFileDialog.getSaveFileName(self,'导出当前区间（请使用新文件名）','','CSV (*.csv)')
            if not option:return
            if Path(option).exists():
                self.info.setPlainText('为避免覆盖已有采样数据，请选择尚不存在的新文件名。');return
        if kind=='arithmetic':
            choices=[str(i+1)+': '+self.label(k) for i,k in enumerate(self.keys)]
            title,ok=W.QInputDialog.getItem(self,'通道运算','B 通道（在 A 的时间点上线性插值，限重叠时段）',choices,0,False)
            if not ok:return
            other=self.keys[choices.index(title)]
            option,ok=W.QInputDialog.getItem(self,'通道运算','A '+ self.label(key)+' 与 B 的运算',['+','-','*','/'],0,False)
            if not ok:return
        self.queue.append(('analyze',(kind,key,a,b,other,option)))
        self.info.setPlainText(f'正在处理 {self.label(key)}，原始区间 [{number(a)}, {number(b)}] s…')

    def show_analysis(self,args,res):
        kind,key,a,b,other,option=args
        ch=key[1]
        if kind=='csv':
            self.info.setPlainText(f'已导出 {res} 个原始样本：\n{option}');return
        if kind=='frequency':
            self.info.setPlainText(f"{ch} · 上升沿测频\n频率 {number(res['frequency_hz'])} Hz\n周期中位数 {number(res['period_s'])} s\n周期数 {res['cycles']}    阈值 {number(res['threshold'])}\n最短/最长周期 {number(res['min_period_s'])} / {number(res['max_period_s'])} s")
            return
        if kind=='fft':
            x,y,changed,n=res
            title=f'{ch} · FFT'
            horizontal,units,vertical='频率','Hz','单边峰值幅度（原信号单位）'
            note='原始时间步不均匀：已线性重采样；高频分量可能失真。' if changed else '输入为等间隔采样。'
            note+=f' · {option["window"]} · N={n} · Δf={number(x[1])} Hz · Fs={number(n*x[1])} Hz'
        else:
            x,y,changed=res
            title=f'{key[1]} {option} {other[1]}'
            horizontal,units,vertical='时间','s','计算值'
            note='不同采样时轴，已在重叠时间范围把 B 线性插值到 A；不适用于门极阶跃等离散信号。' if changed else '两通道时间点一致，未插值。'
        self.info.setPlainText(f'{title}，原始区间 [{number(a)}, {number(b)}] s\n{note}')
        win=pg.PlotWidget(viewBox=ScopeViewBox()); win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose); win.resize(900,450)
        win.setWindowTitle(title); p=win.getPlotItem();vb=p.getViewBox();vb.resetRequested.connect(vb.autoRange); p.showGrid(x=True,y=True,alpha=.2)
        p.setTitle(html.escape(title)+' | '+note); p.setLabel('bottom',horizontal,units=units); p.setLabel('left',vertical)
        curve=p.plot(pen=COLORS[0]); curve.setDownsampling(auto=True,method='peak'); curve.setClipToView(True)
        curve.setData(x,y,connect='finite')
        self.result_windows.append(win);self.decorate_plot(p,result=True);self.style_plots()
        win.destroyed.connect(lambda *_:self._forget_result(win))
        win.show()

    def _forget_result(self,win):
        if win in self.result_windows:self.result_windows.remove(win)

    def tick(self):
        self.sync_tick();self.start_switch()
        self.update_overlay();self.stats_tick()
        if self.calc_dialog is not None:self.calc_panel.tick()
        if self.cursors.isChecked():mx.note_default(self);mx.note_update(self)
        for path,deadline in list(self.retry_open.items()):
            if time.monotonic()>=deadline:self.queue.append(('open',(path,)));self.retry_open.pop(path,None)
        if self.future is not None:
            if not self.future.done(): return
            f,job,args=self.future,self.job,self.args
            self.future=None
            try:
                res=f.result()
                if job=='open' and self.switching and args[0]==self.switching[0]:
                    self.finish_switch(args[0],res);self.apply_switched_preview(args[0]);return
                if job=='open' and args[0] in self.derived_paths and args[0] not in self.calc_meta:
                    p=args[0];self.derived_paths.discard(p);self.opening.discard(p);self.load_pending.discard(p);self.open_deadline.pop(p,None)
                    self.queue.append(('close',(p,)));return
                if job=='open':
                    self.open_deadline.pop(args[0],None);self.first_frame=True;self.set_stage('加载波形 / 准备首帧…',True)
                    self.opening.discard(args[0]);self.counts[args[0]]=res[3];self.record_ports[args[0]]=res[4];self.record_slots[args[0]]=res[5];self.wired[args[0]]=res[6];self.bind_wire_names(args[0],res);self.hints.update({(args[0],c):v for c,v in res[2].items()}); self.add_rows(args[0],res[0])
                elif job=='frame':
                    rows,bounds,target,grew,done,indexed,counts=res
                    if args[0]==self.rev:
                        self.bounds=bounds;self.run_done=done;self.indexed=indexed;self.counts=counts
                        if args[2] is not None:self.refresh_consumed=args[2]
                        if rows:
                            self.display_issue=''
                            if not any(np.isfinite(xy[1]).any() for xy in rows.values()):
                                spans=[bounds.get(path) for path in {k[0] for k in rows}];outside=all(b and (target[0]>b[1] or target[1]<b[0]) for b in spans)
                                if outside:
                                    self.display_issue='此时间范围超出当前快照，' + ('可在“视图”中刷新快照一次' if not all(done[k[0]] for k in rows) else '当前录波已结束；F 查看全时段')
                                elif all(spans):self.display_issue='当前时间范围内没有有效波形'
                        self.update_stage(grew)
                        if self.display_issue:self.set_stage(self.display_issue,False)
                        if grew:
                            if self.cursors.isChecked():self.request_cursor_read()
                            self.schedule_stats()
                        self.range_busy=True
                        try:
                            if self.plots and self._xlim()!=target: self.plots[0].setXRange(*target,padding=0)
                            for k,xy in rows.items():
                                if k in self.curves:self.paint_curve(k,*xy)
                            if self.y_pending:self.seed_y()
                            if self.model_x_seed and any(b is not None for b in self.bounds.values()):
                                self.model_x_seed=False
                                if self.cursors.isChecked():self.cursor_toggled(True)
                        finally:
                            self.range_busy=False
                        if args[1] and any(b is not None for b in self.bounds.values()):
                            self.fit_pending=False
                            if self.fit_cursor:
                                xy=self.fit_cursor=='xy';self.fit_cursor=None
                                if xy:
                                    for p in self.plots:p.getViewBox().updateAutoRange()
                                self.rehome(True,None if xy else [])
                        self.first_frame=False;self.dirty=False
                        if any(b is not None for b in self.bounds.values()):self.view_ready=True
                        for path in tuple(self.load_pending):
                            if path in self.paths and (self.bounds.get(path) is not None or self.run_done.get(path)):self.load_pending.discard(path)
                        self.update_overlay()
                elif job=='auto_y' and args[0]==self.y_ticket and tuple(self._xlim())==args[2]:self.apply_y(res)
                elif job=='cursor_values' and self.cursors.isChecked() and args[0]==self.cursor_rev:
                    self.show_cursor_values(res,args[2],args[3])
                elif job=='archive':self.info.setPlainText('已保存完整录波：'+res+'\n文件 → 打开 / 对比仿真… 可直接打开此目录。');self.last_dir=str(Path(res).parent)
                elif job=='analyze': self.show_analysis(args,res)
                elif job=='calculate':self.finish_calc(res,args)
            except Exception as exc:
                self.range_busy=False
                if job=='open':
                    path=args[0]
                    if isinstance(exc,FileNotFoundError) and time.monotonic()<self.open_deadline.get(path,0):
                        self.retry_open[path]=time.monotonic()+.35;self.set_stage('等待记录清单…',True);return
                    self.opening.discard(path);self.load_pending.discard(path);self.open_deadline.pop(path,None);self.set_stage('打开失败',False)
                    if self.switching and self.switching[0]==path:self.switching=None
                    if self.deferred_preview and self.deferred_preview[0]==path:self.deferred_preview=None
                if job=='frame':self.load_pending.difference_update(self.paths);self.set_stage('读取失败',False)
                if job=='frame':
                    self.error_paused=True
                msg=f'{job}: {type(exc).__name__}: {exc}'
                if job=='frame': msg+='；修复后点“全时段”重试。'
                if job=='calculate':msg=self.calc_panel.error(exc,args)
                else:self.info.setPlainText(msg)
                self.statusBar().showMessage(msg)
        self.start_switch()
        if self.queue:
            job,args=self.queue.popleft()
            fn=getattr(self.engine,job)
            self.submit(job,args,fn,args[1:] if job=='auto_y' else args)
            return
        now=time.monotonic()
        if self.cursor_dirty and now>=self.next_cursor_read and self.paths:
            self.cursor_dirty=False;self.next_cursor_read=now+.10
            params=(mx.selected(self,'x'),*self.cursor)
            self.submit('cursor_values',(self.cursor_rev,*params),self.engine.cursor_values,params);return
        if self.error_paused or not self.paths:return
        if any(p.getViewBox().dragging for p in self.plots):return
        poll=now-self.last_poll >= .25
        if not self.dirty and not poll and self.refresh_consumed==self.refresh_serial:return
        if poll: self.last_poll=now
        width=max(200,max((int(p.getViewBox().width()) for p in self.plots),default=200))
        draw_keys=tuple(self.curves)
        if self.mode.currentIndex()!=3:
            bar=self.scroll.verticalScrollBar(); top=bar.value(); bottom=top+self.scroll.viewport().height()
            draw_keys=tuple(k for k,p in self.plots_by_key.items() if p.sceneBoundingRect().bottom()>=top-130 and p.sceneBoundingRect().top()<=bottom+130)
        explicit=self.refresh_consumed!=self.refresh_serial and not self.first_frame
        advance=not self.first_frame and (explicit or (poll and self.follow.isChecked()))
        params=(draw_keys,self._xlim(),min(16384,max(256,width*2)),self.dirty,poll,
                self.follow.isChecked(),self.span.value(),next(iter(self.paths)),self.fit_pending,self.progress_writer() if self.load_pending else None,tuple(self.curves),advance,{k:self.channel_mode(k) for k in self.curves})
        if self.first_frame:self.set_stage('加载首帧 / 准备波形…',True)
        self.submit('frame',(self.rev,self.fit_pending,self.refresh_serial if explicit else None),self.engine.frame,params)

    def submit(self,job,args,fn,params):
        self.job,self.args=job,args
        fixed=self.counts.copy()
        def execute():
            if job not in ('open','close','close_after_stats','archive'):self.engine.restore_limits(fixed)
            return fn(*params)
        self.future=self.executor.submit(execute)

    def save_layout(self):
        name,_=W.QFileDialog.getSaveFileName(self,'保存布局','','FastScope 布局 (*.json)')
        if not name: return
        try: Path(name).write_text(json.dumps(self.layout_data(),ensure_ascii=False,indent=2),encoding='utf-8')
        except OSError as exc: W.QMessageBox.warning(self,'保存失败',str(exc))

    def paths_order_index(self,path,model):
        return 0 if model else list(self.paths).index(path)
    def commit_layout(self):
        self.schedule_layout();self.flush_layout()
    def layout_data(self,model=False):
        from . import h22_order
        records=[]
        for p in self.paths:
            if model and p!=self.model_primary:continue
            channels={}
            for i,(path,ch) in enumerate(self.keys):
                if path==p:
                    channels[ch]=[self.table.item(i,0).checkState()==Qt.CheckState.Checked,self.table.item(i,2).text(),self.table.item(i,0).text()]
            records.append(channels)
        active=set(self.keys)
        return {'format':'FastScopeLayout1','captured_slots':[[[*key,ch] for key,ch in (self.wire_slots if p==self.preview.primary else self.record_slots).get(p,{}).items() if (p,ch) in active] for p in self.paths if not model or p==self.model_primary],'pending_channels':self.preview.serial() if not self.paths or self.preview.primary in self.paths else [],'mode':self.mode.currentIndex(),'span':self.span.value(),
                'follow':self.follow.isChecked(),'sync':self.sync.isChecked(),'sync_group':self.peer_controller.group if self.sync.isChecked() else '','sync_peers':self.peer_controller.preferred,'cursor_positions':list(self.cursor),
                'y_positions':[[[str(self.paths_order_index(key[0],model)),key[1]] for key in group]+[list(pos)] for group,pos in self.y_saved.items() if group and all(key in self.keys and (not model or key[0]==self.model_primary) for key in group)],
                'records':records,'background':self.background,
                'styles':[{ch:ui.style(self.styles[(p,ch)]) for ch in self.paths[p] if (p,ch) in self.styles} for p in self.paths if not model or p==self.model_primary],
                'time_unit':self.x_unit,'axis_x':self.explicit_x,'axis_y':[{ch:self.axis_y[p,ch] for ch in self.paths[p] if (p,ch) in self.axis_y} for p in self.paths if not model or p==self.model_primary],
                'measure_selection':mx.export_choices(self,model),'group_order':h22_order.serial(self,model),
                'stat_cols':self.stat_cols,'threshold':self.threshold,'xcursor':self.cursors.isChecked(),'ycursor':self.y_cursors.isChecked(),
                'size':[self.normalGeometry().width(),self.normalGeometry().height()] if self.isMaximized() else [self.width(),self.height()],'split':self.splitter.sizes(),'cursor_fraction':self.panel_ratio}

    def load_layout(self):
        name,_=W.QFileDialog.getOpenFileName(self,'读取布局','','FastScope 布局 (*.json)')
        if not name:return
        try: self.apply_layout(json.loads(Path(name).read_text(encoding='utf-8')))
        except (OSError,ValueError,TypeError,KeyError,IndexError) as exc: W.QMessageBox.warning(self,'无法读取',str(exc))

    def apply_layout(self,d):
        if not isinstance(d,dict) or d.get('format')!='FastScopeLayout1': raise ValueError('不支持的布局格式')
        if self.owned and (not self.paths or self.preview.primary in self.paths):self.preview.load(d.get('pending_channels'))
        # H16 layouts record the source identity separately from the editable
        # display label. Do not apply an old alias/style to a different port.
        primary=self.preview.primary;maps=d.get('captured_slots')
        if self.owned and primary in self.paths and isinstance(maps,list):
            index=list(self.paths).index(primary)
            if index<len(maps) and isinstance(maps[index],list):
                slots=self.wire_slots.get(primary,{});allowed=set()
                for r in maps[index]:
                    if isinstance(r,list) and len(r)==4 and type(r[0])==int and type(r[1])==int and isinstance(r[2],str) and isinstance(r[3],str):
                        if slots.get(tuple(r[:3]))==r[3]:allowed.add(r[3])
                d=dict(d)
                for field in ('records','styles','axis_y'):
                    seq=d.get(field)
                    if isinstance(seq,list) and index<len(seq) and isinstance(seq[index],dict):
                        seq=list(seq);seq[index]={k:v for k,v in seq[index].items() if k in allowed};d[field]=seq
        mode=int(d['mode']); span=float(d['span']); rec=d['records']
        if not 0<=mode<len(MODES) or not math.isfinite(span) or span<=0 or not isinstance(rec,list):raise ValueError('无效的布局')
        self.x_unit=d.get('time_unit') if isinstance(d.get('time_unit'),str) and d.get('time_unit') in ux.UNITS else 'auto'
        self.explicit_x=ux.limits(d.get('axis_x'));self.axis_y={}
        if isinstance(d.get('axis_y'),list):
            for path,yconf in zip(self.paths,d['axis_y']):
                if not isinstance(yconf,dict):continue
                for ch in self.paths[path]:
                    c=ux.valid_y(yconf.get(ch))
                    if c:self.axis_y[path,ch]=c
        from . import h22_order
        self.group_order=h22_order.valid(d.get('group_order'))
        mx.import_choices(self,d.get('measure_selection'))
        cols=d.get('stat_cols');self.stat_cols=([k for k in ui.COLS if k in cols] if isinstance(cols,list) else []) or list(ui.DEFAULT_COLS)
        th=d.get('threshold');self.threshold=th if type(th) in (int,float) and math.isfinite(th) else None
        if self.stats_dialog and hasattr(self,'stats_options_refresh'):self.stats_options_refresh()
        styles=d.get('styles',[])
        if isinstance(styles,list):
            for p,recstyle in zip(self.paths,styles):
                if isinstance(recstyle,dict):
                    for ch in self.paths[p]:
                        if ch in recstyle:self.styles[p,ch]=ui.style(recstyle[ch])
                        else:self.styles.pop((p,ch),None)
        updates=[]
        for i,(p,ch) in enumerate(self.keys):
            n=list(self.paths).index(p)
            if n>=len(rec): continue
            if not isinstance(rec[n],dict):raise ValueError('无效的记录')
            if ch not in rec[n]:continue
            conf=rec[n][ch]
            if not isinstance(conf,list) or len(conf) not in (2,3) or not isinstance(conf[0],bool) or not isinstance(conf[1],str):
                raise ValueError('无效的通道配置')
            updates.append((i,conf[0],conf[1],self.restored_caption(p,ch,str(conf[2])) if len(conf)>2 else self.default_name(p,ch)))
        self.tree_busy=True
        try:
            for i,on,g,display in updates:
                self.table.item(i,0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.table.item(i,2).setText(g)
                self.table.item(i,0).setText(display)
        finally:self.tree_busy=False
        size=d.get('size');split=d.get('split')
        if not self.isMaximized() and isinstance(size,list) and len(size)==2 and all(type(v) is int and 0<v<20000 for v in size):
            screen=self.screen().availableGeometry()
            self.resize(min(size[0],screen.width()),min(size[1],screen.height()))
        if isinstance(split,list) and len(split)==2 and all(type(v) is int and 0<v<20000 for v in split):
            self.splitter.setSizes(split)
        ratio=d.get('cursor_fraction',.32)
        self.panel_ratio=max(.15,min(.65,ratio)) if type(ratio) in (int,float) and math.isfinite(ratio) else .32
        self.set_background(d.get('background','#18212b'));self.cursors.setChecked(d.get('xcursor',False) is True);self.y_cursors.setChecked(d.get('ycursor',False) is True)
        if self.cursors.isChecked():self.size_panel()
        if self.sync.isEnabled() and type(d.get('sync')) is bool:
            self.peer_controller.restore(d)
        def pair(a):
            return isinstance(a,list) and len(a)==2 and all(type(v) in (int,float) and math.isfinite(v) for v in a)
        self.restored_cursor=pair(d.get('cursor_positions'))
        if self.restored_cursor:
            self.cursor=list(d['cursor_positions'])
        for entry in d.get('y_positions',[]) if isinstance(d.get('y_positions'),list) else ():
            if not isinstance(entry,list) or len(entry)<2 or not pair(entry[-1]):continue
            try:keys=tuple((list(self.paths)[int(n)],ch) for n,ch in entry[:-1] if isinstance(ch,str))
            except (ValueError,IndexError,TypeError):continue
            if keys and all(k in self.keys for k in keys):self.y_saved[keys]=tuple(entry[-1])
        self.applying_layout=True
        try:self.span.setValue(span);self.follow.setChecked(bool(d.get('follow',False)))
        finally:self.applying_layout=False
        if mode!=self.mode.currentIndex():self.mode.setCurrentIndex(mode)
        else:self.rebuild()
        if self.plots and self.explicit_x and not self.follow.isChecked():
            self.fit_pending=False;self.plots[0].setXRange(*self.explicit_x,padding=0);self.invalidate()

    def show_owned(self):
        if self.owned:
            self.showMaximized()
        else:self.show()
        self.raise_();self.activateWindow()
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'rev'): self.invalidate()
        if hasattr(self,'layout_timer'): self.schedule_layout()

    def closeEvent(self,e):
        W.QApplication.instance().removeEventFilter(self)
        self.peer_controller.close()
        if self.bus:self.bus.close();self.bus=None
        self.preview.persist();self.save_view();self.closing_event.set();self.overlay.hide();self.flush_layout();self.timer.stop()
        if self.calc_dialog is not None:self.calc_panel.cancel()
        if self.stats_stop:self.stats_stop.set()
        self.stats_executor.shutdown(wait=False,cancel_futures=True)
        wins,self.windows=self.windows,[]
        for win in wins:win.close()
        for win in list(self.result_windows)+list(self.history_windows):win.close()
        # Queue teardown after any in-flight disk read. No Qt object is used in the worker.
        self.executor.submit(self.engine.close_after_stats,None,self.stats_future)
        self.executor.shutdown(wait=False)
        super().closeEvent(e)


def main(argv=None):
    p=argparse.ArgumentParser(description='FastScope 仿真波形查看器')
    p.add_argument('run',nargs='*',help='仿真目录或 manifest.json，可以指定多个')
    p.add_argument('--owner-stdin',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--follow',action='store_true',help='实时跟随主仿真')
    p.add_argument('--span',type=float,default=.01,help='跟随时间跨度（秒）')
    p.add_argument('--xsync-token',help=argparse.SUPPRESS)
    for flag in ('--scope-name','--model-name','--block-path'):p.add_argument(flag,default='',help=argparse.SUPPRESS)
    p.add_argument('--preview-layout-dir',help=argparse.SUPPRESS)
    p.add_argument('--configured-ports',type=int,choices=range(1,129),help=argparse.SUPPRESS)
    args=p.parse_args(argv)
    if not math.isfinite(args.span) or args.span<=0:p.error('--span 必须为正数')
    pg.setConfigOptions(antialias=False,background='#18212b',foreground='#e3e8ee')
    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FastScope.Simulink.Viewer')
        except (OSError,AttributeError):pass
    app=W.QApplication.instance() or W.QApplication(sys.argv[:1]);app.setWindowIcon(ux.app_icon())
    w=ScopeWindow(args.run,owned=args.owner_stdin,token=args.xsync_token,ports=args.configured_ports,preview_dir=args.preview_layout_dir,owner_title=(args.scope_name,args.model_name,args.block_path))
    if not w.preview.base or args.follow:w.follow.setChecked(args.follow)
    if not w.preview.base or args.span!=.01:w.span.setValue(args.span)
    if args.owner_stdin:w.show_owned()
    else:w.show()
    if args.owner_stdin:
        monitor=OwnerWatch(w)
        def shutdown():w.close();app.quit()
        monitor.previewRequested.connect(w.configure_preview,Qt.ConnectionType.QueuedConnection);monitor.configRequested.connect(w.configure_ports,Qt.ConnectionType.QueuedConnection);monitor.switchRequested.connect(w.request_switch,Qt.ConnectionType.QueuedConnection);monitor.showRequested.connect(w.show_owned,Qt.ConnectionType.QueuedConnection);monitor.closed.connect(shutdown,Qt.ConnectionType.QueuedConnection);monitor.start()
    return app.exec()
