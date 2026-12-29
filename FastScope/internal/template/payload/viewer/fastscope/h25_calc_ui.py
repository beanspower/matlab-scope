"""Calculator progress mailbox + non-modal recovery. Worker never calls Qt."""
import errno
import math
import threading
import time

from PySide6 import QtCore, QtWidgets as W


class Ticket:
    def __init__(self, refs, counts, base, selected):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.latest = None
        self.started = time.monotonic()
        self.counts = {p: counts[p] for p, _ in refs.values() if p in counts}
        self.base = base
        self.selected = selected

    def report(self, done, total, phase):
        with self.lock:
            self.latest = (int(done), int(total), str(phase))

    def snapshot(self):
        with self.lock:
            return self.latest


def finite_pair(values):
    try:
        a,b = sorted(map(float,values))
        return (a,b) if math.isfinite(a) and math.isfinite(b) and a < b else None
    except (TypeError,ValueError):
        return None


def intersection(a,b):
    if a is None or b is None:
        return None
    l,r=max(a[0],b[0]),min(a[1],b[1])
    return (l,r) if l < r else None


class Panel:
    def __init__(self, w, layout):
        self.w = w
        self.ticket = self.failure = None
        row=W.QHBoxLayout();layout.addLayout(row)
        self.bar=W.QProgressBar();self.bar.setAccessibleName('计算进度');row.addWidget(self.bar,1)
        self.stop=W.QPushButton('取消计算');row.addWidget(self.stop);self.stop.clicked.connect(self.cancel)
        self.phase=W.QLabel();self.phase.setWordWrap(True);self.phase.setTextFormat(QtCore.Qt.TextFormat.PlainText);layout.addWidget(self.phase)
        self.recovery=W.QWidget();flow=W.QHBoxLayout(self.recovery);flow.setContentsMargins(0,0,0,0);layout.addWidget(self.recovery)
        self.actions={}
        for i,label in [(2,'按当前视窗重试'),(1,'按 X 双游标重试'),(0,'重试原范围')]:
            btn=W.QPushButton(label);flow.addWidget(btn);btn.clicked.connect(lambda _,n=i:self.retry(n));self.actions[i]=btn
        self.dismiss=W.QPushButton('取消');flow.addWidget(self.dismiss);self.dismiss.clicked.connect(self.forget)
        self.recovery.hide();self.bar.hide();self.stop.hide();self.phase.hide()
        w.calc_dialog.finished.connect(lambda _:self.cancel() if self.ticket else self.forget())
        for signal in (w.calc_expr.textChanged,w.calc_name.textChanged,w.calc_range.currentIndexChanged,w.calc_align.currentIndexChanged):
            signal.connect(self.forget)

    def forget(self,*_):
        self.failure=None;self.recovery.hide()

    def begin(self,refs,counts,bounds,selected):
        self.forget()
        bases=[bounds.get(p) for p,_ in refs.values()]
        base=(max(x[0] for x in bases),min(x[1] for x in bases)) if bases and all(b is not None for b in bases) else None
        return self.begin_fixed(refs,counts,base,selected)

    def begin_fixed(self,refs,counts,base,selected):
        self.forget();self.ticket=Ticket(refs,counts,base,selected)
        self.bar.setRange(0,0);self.stop.setEnabled(True);self.bar.show();self.stop.show();self.phase.show()
        for field in (self.w.calc_range,self.w.calc_expr,self.w.calc_name,self.w.calc_align):field.setEnabled(False)
        self.tick()
        return self.ticket

    def cancel(self):
        if self.ticket:
            self.ticket.cancelled.set();self.stop.setEnabled(False);self.tick()

    def tick(self):
        t=self.ticket
        if not t:
            if self.failure is not None and self.recovery.isVisible():
                for i in (1,2):self.actions[i].setEnabled(self.smaller(i) is not None)
            return
        data=t.snapshot();label='等待计算线程…';elapsed=time.monotonic()-t.started
        if data:
            done,total,label=data
            if total>0:
                self.bar.setRange(0,1000);self.bar.setValue(max(0,min(1000,(1000*done)//total)))
                label=f'{label}：{done:,} / {total:,}'
            else:self.bar.setRange(0,0)
        if t.cancelled.is_set():label='正在取消并清理临时结果…'
        self.phase.setText(f'{label}   ·   已用 {elapsed:.1f} 秒')

    def end(self):
        t,self.ticket=self.ticket,None
        self.bar.hide();self.stop.hide()
        self.phase.setText(f'已用 {time.monotonic()-t.started:.1f} 秒') if t else self.phase.hide()
        for field in (self.w.calc_range,self.w.calc_expr,self.w.calc_name,self.w.calc_align):field.setEnabled(True)
        self.w.calc_do.setEnabled(True)
        return t

    def error(self,exc,args):
        from .h22_calculation import CalculationCancelled, CalculationResourceError
        w=self.w;info=w.calc_pending;w.calc_pending=None;t=self.end()
        if isinstance(exc,CalculationCancelled) or t and t.cancelled.is_set():
            msg='已取消计算；没有添加部分结果。'
        elif isinstance(exc,(CalculationResourceError,MemoryError)) or (isinstance(exc,OSError) and
              (exc.errno in (errno.ENOMEM,errno.ENOSPC,getattr(errno,'EDQUOT',-1)) or getattr(exc,'winerror',None) in (8,14,39,112,1455))):
            msg=('计算未完成，没有添加部分结果。请缩小 X 范围后重试；若内存不足，可关闭其他程序；'
                 '若临时磁盘空间不足，请释放空间。')
            reason=str(exc).strip() or type(exc).__name__;msg+='\n原因：'+reason
            if info and t:
                self.failure=(args,info,t);self.recovery.show()
                for i in (1,2):self.actions[i].setEnabled(self.smaller(i) is not None)
        else:msg=f'计算失败：{exc}'
        w.calc_out.setText(msg);return msg

    def smaller(self,i):
        if not self.failure or i not in (1,2):return None
        args,info,t=self.failure;w=self.w
        if i==1 and not w.cursors.isChecked():return None
        proposed=finite_pair(w.cursor if i==1 else w._xlim())
        old=t.base if t.selected is None else intersection(t.base,t.selected)
        # Intersect the original data snapshot, not new data appended since failure.
        candidate=intersection(old,proposed)
        return candidate if candidate and candidate!=old else None

    def retry(self,i):
        if not self.failure:return
        args,info,old=self.failure;refs,epochs,mode=info;w=self.w
        if not all(w.calc_epochs.get(p) is v for p,v in epochs.items()) or not all(k in w.keys for k in refs.values()):
            self.forget();w.calc_out.setText('来源通道已更改，请重新选择信号。');return
        selected=self.smaller(i) if i else old.selected
        if i and selected is None:
            w.calc_out.setText('请缩小当前视窗或 X 双游标范围后重试。');return
        if i:mode='重试：'+('仅 X 双游标区间' if i==1 else '仅当前视窗')
        t=self.begin_fixed(refs,old.counts,old.base,selected)
        lo,hi=selected or (None,None)
        w.calc_pending=(refs,epochs,mode);w.calc_do.setEnabled(False);w.calc_out.setText('正在计算…')
        w.queue.append(('calculate',(args[0],refs,lo,hi,args[4],args[5],t)))
