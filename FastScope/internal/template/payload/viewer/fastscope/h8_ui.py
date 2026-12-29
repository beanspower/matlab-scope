"""H8 presentation controls; no file or waveform reads on the GUI thread."""
import math,re
from pathlib import Path
from . import h12_ui as ux
from . import h22_controls as controls
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import numpy as np
import pyqtgraph as pg
Qt=C.Qt
DEFAULT_COLS=['max','min','mean','period_s','frequency_hz']
COLS={'max':'最大值','min':'最小值','mean':'时间均值','period_s':'周期 (s)','frequency_hz':'频率 (Hz)','rms':'时间 RMS','pp':'峰峰值','integral':'积分','ton_s':'Ton (s)','toff_s':'Toff (s)','duty_pos':'正占空 (%)','duty_neg':'负占空 (%)','count':'样本数','cycles':'完整周期数','threshold':'实际阈值'}
PENS={'实线':Qt.PenStyle.SolidLine,'虚线':Qt.PenStyle.DashLine,'点线':Qt.PenStyle.DotLine,'点划线':Qt.PenStyle.DashDotLine}
MARKS={'无':None,'圆点':'o','方块':'s','三角':'t','叉号':'x'}
LINE={'自动':'auto','线性':'linear','阶梯 / 保持':'zoh'}
def style(value):
    d=value if isinstance(value,dict) else {}
    return {'color':G.QColor(d['color']).name() if isinstance(d.get('color'),str) and G.QColor(d['color']).isValid() else '',
            'opacity':d.get('opacity') if type(d.get('opacity')) is int and 1<=d['opacity']<=100 else 100,
            'width':d.get('width') if type(d.get('width')) is int and 1<=d['width']<=6 else 1,
            'pen':d.get('pen') if isinstance(d.get('pen'),str) and d['pen'] in PENS else '实线',
            'marker':d.get('marker') if isinstance(d.get('marker'),str) and d['marker'] in MARKS else '无',
            'mode':d.get('mode') if d.get('mode') in ('linear','zoh') else 'auto'}

def icon(tag):
    pm=G.QPixmap(26,26);pm.fill(Qt.GlobalColor.transparent)
    p=G.QPainter(pm);p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    pen=G.QPen(W.QApplication.palette().color(G.QPalette.ColorRole.WindowText),1.8);p.setPen(pen)
    def line(x,y,a,b):p.drawLine(x,y,a,b)
    if tag in ('zx','zy','box'):
        p.drawEllipse(2,2,16,16);line(16,16,23,23)
        if tag=='zx':line(4,10,16,10);line(4,10,7,7);line(4,10,7,13);line(16,10,13,7);line(16,10,13,13)
        elif tag=='zy':line(10,4,10,16);line(10,4,7,7);line(10,4,13,7);line(10,16,7,13);line(10,16,13,13)
        else:p.drawRect(6,6,8,8)
    elif tag in ('full','ay'):
        if tag=='ay':p.translate(13,13);p.rotate(90);p.translate(-13,-13)
        for x in (3,23):line(x,4,x,22)
        line(5,13,21,13);line(5,13,9,9);line(5,13,9,17);line(21,13,17,9);line(21,13,17,17)
    elif tag in ('x','y'):
        if tag=='y':p.translate(13,13);p.rotate(90);p.translate(-13,-13)
        for x in (8,18):
            for y in (3,10,17):line(x,y,x,y+4)
    elif tag=='copy':p.drawRect(4,3,13,15);p.fillRect(9,8,13,15,W.QApplication.palette().color(G.QPalette.ColorRole.Window));p.drawRect(9,8,13,15)
    elif tag in ('eye','off','half'):
        path=G.QPainterPath(C.QPointF(2,13));path.quadTo(13,-1,24,13);path.quadTo(13,27,2,13);p.drawPath(path);p.drawEllipse(10,10,6,6)
        if tag=='off':line(3,23,23,3)
        if tag=='half':line(9,13,17,13)
    elif tag=='stats':
        p.drawRect(2,4,22,18);line(2,10,24,10);line(10,4,10,22);line(2,16,24,16)
    elif tag=='calc':
        p.drawRoundedRect(4,2,18,22,2,2);p.drawRect(7,5,12,5)
        for x in (8,13,18):
            for y in (14,19):p.drawPoint(x,y)
    elif tag=='folder':
        p.drawPolygon(G.QPolygon([C.QPoint(x,y) for x,y in ((2,6),(10,6),(13,9),(23,9),(23,21),(2,21))]))
    p.end();return G.QIcon(pm)

class LegacyTable(W.QTableWidget):
    # Compact row model shared with pre-H8 layout/calculator code.
    def editItem(self,it):
        tree=self.parent_scope.tree;node=tree.items.get(self.parent_scope.keys[it.row()])
        if node is not None:tree.setCurrentItem(node,it.column());tree.setFocus();tree.editItem(node,it.column())

class _SignalTree(W.QTreeWidget):
    def __init__(self,w):
        super().__init__();self.w=w;self.items={};self.nodes={};self.records={};self.calc_nodes={};self.icons={s:icon(s) for s in ('eye','off','half')}
        self.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection);self.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self._eye_press=None
        self.setColumnCount(4);self.setHeaderLabels(['仿真记录 / Scope / 通道','显示','组','状态']);self.setColumnWidth(3,72);self.setColumnHidden(3,True);self.setColumnWidth(1,44);self.setColumnWidth(2,43)
        self.header().setStretchLastSection(False);self.header().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch)
        self.itemClicked.connect(self.click_item);self.currentItemChanged.connect(self.select_item);self.itemChanged.connect(self.edit_item)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.customContextMenuRequested.connect(self.context)
    @staticmethod
    def generation(p):
        d=Path(p);grouped=bool(re.fullmatch(r'[0-9]{6}_[0-9]{6}(?:_[0-9]+)?',d.parent.name))
        return (str(d.parent) if grouped else str(d),grouped)
    def channel(self,it):
        return it.data(0,Qt.ItemDataRole.UserRole) if it is not None else None
    def leaves(self,it):
        if self.channel(it) or self.w.preview.key(it):return [it]
        return [v for j in range(it.childCount()) for v in self.leaves(it.child(j))]
    def is_on(self,it):
        pk=self.w.preview.key(it)
        if pk:return self.w.preview.conf(pk)[0]
        key=self.channel(it)
        return bool(key and self.w.table.item(self.w.keys.index(tuple(key)),0).checkState()==Qt.CheckState.Checked)
    def refresh(self):
        w=self.w;b=C.QSignalBlocker(self)
        active=set(w.keys)
        for k,it in list(self.items.items()):
            if k not in active:
                it.parent().removeChild(it);del self.items[k]
        for k,branch in list(self.calc_nodes.items()):
            if not branch.childCount():
                branch.parent().removeChild(branch);del self.calc_nodes[k]
        for p in list(self.nodes):
            if p not in w.paths:
                par=self.nodes.pop(p);par.parent().removeChild(par)
                self.items={k:v for k,v in self.items.items() if k[0]!=p}
        for rec,root in list(self.records.items()):
            if not root.childCount():
                self.takeTopLevelItem(self.indexOfTopLevelItem(root));del self.records[rec]
        counters={};totals={}
        for p in w.paths:
            if p in w.derived_paths:continue
            rec=self.generation(p)
            if p not in self.nodes:
                if rec not in self.records:
                    root=W.QTreeWidgetItem(self,['仿真 · '+Path(rec[0]).name,'','']);root.setExpanded(True);root.setToolTip(0,rec[0]);self.records[rec]=root
                parent=W.QTreeWidgetItem(self.records[rec],['','','']);self.nodes[p]=parent;parent.setExpanded(True);parent.setToolTip(0,p)
            self.nodes[p].setText(0,w.alias[p]+' · '+Path(p).name if rec[1] else w.alias[p]+' · Scope')
        for i,key in enumerate(w.keys):
            p,ch=key
            if p in w.derived_paths:
                sources=tuple(w.calc_meta[p]['roots']);rec=self.generation(sources[0])
                par=self.calc_nodes.get(sources)
                if par is None:
                    par=W.QTreeWidgetItem(self.records[rec],['计算 · '+' / '.join(w.alias[s] for s in sources),'',''])
                    self.calc_nodes[sources]=par;par.setExpanded(True);par.setToolTip(0,'来源：'+'；'.join(sources))
            else:par=self.nodes[p]
            if key not in self.items:
                it=W.QTreeWidgetItem(par);it.setData(0,Qt.ItemDataRole.UserRole,key);it.setFlags(it.flags()|Qt.ItemFlag.ItemIsEditable);self.items[key]=it
            it=self.items[key];on=w.table.item(i,0).checkState()==Qt.CheckState.Checked
            it.setText(0,w.table.item(i,0).text());it.setText(2,w.table.item(i,2).text());it.setIcon(1,self.icons['eye' if on else 'off'])
            it.setToolTip(1,'点击隐藏' if on else '点击显示');it.setToolTip(0,w.channel_tooltip(p,ch));counters[p]=counters.get(p,0)+int(on)
        def eye(it,n,total,hint):
            it.setIcon(1,self.icons['off' if n==0 else 'eye' if n==total else 'half']);it.setToolTip(1,f'{hint} · {n}/{total} 路')
        for p,par in self.nodes.items():
            n=counters.get(p,0);m=par.childCount();rec=self.generation(p)
            eye(par,n,m,'显示 / 隐藏此 Scope');a,z=totals.get(rec,(0,0));totals[rec]=(a+n,z+m)
        for sources,branch in self.calc_nodes.items():
            leaves=self.leaves(branch);n=sum(self.is_on(it) for it in leaves);m=len(leaves)
            eye(branch,n,m,'显示 / 隐藏计算结果');rec=self.generation(sources[0]);a,z=totals.get(rec,(0,0));totals[rec]=(a+n,z+m)
        for rec,(n,m) in totals.items():eye(self.records[rec],n,m,'显示 / 隐藏该轮已加载的全部 Scope')
        w.preview.refresh()
    def select_item(self,it,*_):
        if it is None:return
        leaf=it
        while not self.channel(leaf) and leaf.childCount():leaf=leaf.child(0)
        if self.w.preview.key(leaf):
            self.w.table.setCurrentCell(-1,-1);return
        key=self.channel(leaf)
        if key and tuple(key) in self.w.keys:
            path,ch=key
            self.w.table.selectRow(self.w.keys.index(tuple(key)))
            if hasattr(self.w,'path_label'):
                source=self.w.calc_meta[path]['roots'][0] if path in self.w.calc_meta else path
                self.w.path_label.setPath(source,'来源：' if path in self.w.calc_meta else '记录：')
    def edit_item(self,it,col):
        pk=self.w.preview.key(it)
        if pk and col in (0,2):
            self.w.preview.change(pk,2 if col==0 else 1,it.text(col).strip() or (pk[2] if col==0 else '1'));self.w.preview.refresh();self.w.commit_layout();return
        key=it.data(0,Qt.ItemDataRole.UserRole)
        if key and col in (0,2):self.w.table.item(self.w.keys.index(tuple(key)),col).setText(it.text(col))
    def click_item(self,it,col):
        self.select_item(it)
        if col!=1:return
        self.set_visible(it)
    def set_visible(self,it,on=None):
        w=self.w;leaf=lambda n:bool(self.channel(n) or w.preview.key(n))
        nodes=([n for n in self.selectedItems() if leaf(n)] if it.isSelected() else [it]) if leaf(it) else self.leaves(it)
        if nodes:self.set_targets(nodes,not all(self.is_on(n) for n in nodes) if on is None else bool(on))
    def set_targets(self,nodes,on):
        w=self.w;w.tree_busy=True;idx={k:i for i,k in enumerate(w.keys)}
        try:
            for node in nodes:
                pk=w.preview.key(node)
                if pk and pk in w.preview.items:w.preview.change(pk,0,on)
                elif self.channel(node) and tuple(self.channel(node)) in idx:w.table.item(idx[tuple(self.channel(node))],0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        finally:w.tree_busy=False
        w.rebuild();w.commit_layout()
    def mousePressEvent(self,e):
        pos=e.position().toPoint();it=self.itemAt(pos)
        if it is not None and e.button()==Qt.MouseButton.LeftButton and self.columnAt(pos.x())==1:
            self._eye_press=it;e.accept();return
        if it is not None and e.button()==Qt.MouseButton.RightButton and it.isSelected():
            e.accept();return
        super().mousePressEvent(e)
    def mouseReleaseEvent(self,e):
        if self._eye_press is not None and e.button()==Qt.MouseButton.LeftButton:
            it=self._eye_press;self._eye_press=None;pos=e.position().toPoint()
            if it is self.itemAt(pos) and self.columnAt(pos.x())==1:self.click_item(it,1)
            e.accept();return
        super().mouseReleaseEvent(e)
    def group_selected(self,merge):
        w=self.w;sel={tuple(self.channel(it)) if self.channel(it) else w.preview.key(it) for it in self.selectedItems()};sel.discard(None)
        if not sel or (merge and len(sel)<2):return
        old=w.mode.currentIndex()
        # Preserve actual displayed partition of unselected channels, including
        # cross-record overlays. IDs are model-local labels, never file paths.
        groups=[w.table.item(i,2).text().strip() or '1' for i in range(len(w.keys))]
        pkeys=list(w.preview.items);groups.extend(w.preview.conf(k)[1] for k in pkeys)
        if old==0:groups=['1']*len(groups)
        elif old in (1,3):groups=[str(i+1) for i in range(len(groups))]
        used=set(groups);next_id=1
        def fresh():
            nonlocal next_id
            while str(next_id) in used:next_id+=1
            result=str(next_id);used.add(result);return result
        shared=fresh() if merge else None
        w.tree_busy=True
        try:
            for i,key in enumerate(w.keys):
                w.table.item(i,2).setText((shared or fresh()) if key in sel else groups[i])
            for i,key in enumerate(pkeys,len(w.keys)):w.preview.change(key,1,(shared or fresh()) if key in sel else groups[i])
        finally:w.tree_busy=False
        if old!=2:w.mode.setCurrentIndex(2)
        else:w.rebuild()
        w.commit_layout()
    def context(self,pos):
        it=self.itemAt(pos)
        if not it:return
        if it.isSelected():self.setCurrentItem(it,0,C.QItemSelectionModel.SelectionFlag.NoUpdate)
        else:self.clearSelection();self.setCurrentItem(it)
        self.select_item(it)
        selected=self.selectedItems() if it.isSelected() else [it]
        targets=[];seen=set()
        for parent in selected:
            for n in self.leaves(parent):
                if id(n) not in seen:targets.append(n);seen.add(id(n))
        show=not any(self.is_on(n) for n in targets)
        m=W.QMenu(self);action=m.addAction('显示' if show else '隐藏');action.setEnabled(bool(targets))
        action.triggered.connect(lambda:self.set_targets(targets,show))
        for rec,root in self.records.items():
            if root is it and rec[1]:
                m.addAction('添加该轮的其他 Scope…',lambda _=False,p=rec[0]:self.w.choose_sibling(p));break
        if it is self.nodes.get(self.w.preview.primary):m.addAction('查看完整历史录波（独立窗口）',self.w.open_full_history)
        if self.channel(it) or self.w.preview.key(it):
            n=sum(bool(self.channel(node) or self.w.preview.key(node)) for node in self.selectedItems())
            m.addAction('合并选中通道到同一子图',lambda:self.group_selected(True)).setEnabled(n>=2)
            m.addAction('拆分选中通道为独立子图',lambda:self.group_selected(False)).setEnabled(n>=1)
            m.addAction('当前通道样式…',lambda:edit_style(self.w,self.w.preview.key(it)))
        m.exec(self.viewport().mapToGlobal(pos))

from .h21_groups import GroupTreeMixin

class SignalTree(GroupTreeMixin,_SignalTree):
    pass

def edit_style(w,pk=None):
    i=w.table.currentRow()
    if pk is None and i<0:return
    key=None if pk else w.keys[i];s=style(w.preview.conf(pk)[3] if pk else w.styles.get(key));d=W.QDialog(w);d.setWindowTitle('曲线样式 · '+(w.preview.conf(pk)[2] if pk else w.label(key)));f=W.QFormLayout(d)
    btn=W.QPushButton(s['color'] or '随主题');f.addRow('颜色',btn)
    def pick():
        col=G.QColorDialog.getColor(G.QColor(s['color'] or '#47bfff'),d)
        if col.isValid():s['color']=col.name();btn.setText(col.name())
    btn.clicked.connect(pick)
    def combo(label,values,selected):
        c=W.QComboBox();c.addItems(list(values));c.setCurrentText(selected);f.addRow(label,c);return c
    pen=combo('线型',PENS,s['pen']);marker=combo('标记（最多约 300 个）',MARKS,s['marker']);mode=combo('插值',LINE,next(k for k,v in LINE.items() if v==s['mode']))
    width=W.QSpinBox();width.setRange(1,6);width.setValue(s['width']);f.addRow('线宽',width)
    opacity=W.QSpinBox();opacity.setRange(1,100);opacity.setSuffix(' %');opacity.setValue(s['opacity']);f.addRow('不透明度',opacity)
    bb=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel|W.QDialogButtonBox.StandardButton.RestoreDefaults);f.addRow(bb)
    bb.accepted.connect(d.accept);bb.rejected.connect(d.reject)
    def reset():s['color']='';btn.setText('随主题');pen.setCurrentIndex(0);marker.setCurrentIndex(0);mode.setCurrentIndex(0);width.setValue(1);opacity.setValue(100)
    bb.button(W.QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(reset)
    if d.exec()==W.QDialog.DialogCode.Accepted:
        conf=dict(s,pen=pen.currentText(),marker=marker.currentText(),mode=LINE[mode.currentText()],width=width.value(),opacity=opacity.value())
        if pk:w.preview.change(pk,3,conf)
        else:w.styles[key]=conf
        w.rebuild();w.commit_layout()

def config_stats(w):
    d=W.QDialog(w);d.setWindowTitle('统计列与测量阈值');lay=W.QGridLayout(d);cc={}
    for i,(k,t) in enumerate(COLS.items()):
        box=W.QCheckBox(t);cc[k]=box;box.setChecked(k in w.stat_cols);lay.addWidget(box,i//3,i%3)
    level=W.QLineEdit('' if w.threshold is None else str(w.threshold));level.setPlaceholderText('留空：各通道最大 / 最小值中点');lay.addWidget(W.QLabel('阈值'),6,0);lay.addWidget(level,6,1,1,2)
    error=W.QLabel();lay.addWidget(error,7,0,1,3);bb=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel);lay.addWidget(bb,8,0,1,3)
    def accept():
        try:
            thresh=float(level.text()) if level.text().strip() else None
            if thresh is not None and not math.isfinite(thresh):raise ValueError()
            cols=[k for k,b in cc.items() if b.isChecked()]
            if not cols:raise ValueError()
        except ValueError:error.setText('至少选一列；阈值应为空或有限数值。');return
        w.stat_cols=cols;w.threshold=thresh;w.schedule_layout();d.accept()
        if w.stats_dialog and w.stats_dialog.isVisible():w.measure()
    bb.accepted.connect(accept);bb.rejected.connect(d.reject);d.exec()

def prepare_stats(w):
    if not w.stats_dialog:
        d=W.QDialog(w);d.setWindowTitle('区间统计 · 原始样本');d.resize(800,350);l=W.QVBoxLayout(d);w.stats_header=W.QLabel();l.addWidget(w.stats_header);w.stats_hint=W.QLabel('准备统计…');l.addWidget(w.stats_hint)
        w.stats_bar=W.QProgressBar();w.stats_bar.setRange(0,0);l.addWidget(w.stats_bar)
        from .h21_measure import choose
        w.stats_select_btn=W.QPushButton('选择统计信号…');w.stats_select_btn.clicked.connect(lambda:choose(w,'stats'));l.addWidget(w.stats_select_btn)
        w.stats_table=W.QTableWidget();w.stats_table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers);l.addWidget(w.stats_table)
        controls.inline_stats(w,l,COLS);w.stats_dialog=d
def show_stats(w,vals,a,b):
    prepare_stats(w)
    w.stats_header.setText(f'A = {a:.8g} s     B = {b:.8g} s     Δt = {b-a:.8g} s     频率 / 占空按完整周期')
    table=w.stats_table;cols=w.stat_cols;table.setColumnCount(len(cols)+1);table.setHorizontalHeaderLabels(['信号']+[COLS[k] for k in cols]);table.setRowCount(len(vals))
    for row,(p,ch,s) in enumerate(vals):
        for col,text in enumerate([w.label((p,ch))]+['—' if s.get(k) is None else f'{s[k]:.8g}' for k in cols]):
            table.setItem(row,col,W.QTableWidgetItem(text))
    table.resizeColumnsToContents()
    w.info.setPlainText(f'已统计 {len(vals)} 路信号。展开“统计指标与阈值”查看 RMS、Ton、Toff、占空比等。')

def commands(w,bar):
    menus={n:w.menuBar().addMenu(n) for n in ('文件','编辑','视图','曲线','坐标轴','游标','测量','帮助')}
    def cmd(menu,title,fn,tag=None,hint=''):
        a=G.QAction(title+(('\t'+hint) if hint else ''),w);a.setToolTip(title+((' ('+hint+')') if hint else ''));a.triggered.connect(lambda _=False:fn())
        if tag:a.setIcon(icon(tag));bar.addAction(a)
        menus[menu].addAction(a);return a
    cmd('文件','打开 / 对比仿真…',w.choose_run,'folder','Ctrl+O');cmd('文件','移除选中记录',lambda:controls.remove_selected_record(w),hint='Delete')
    if w.owned:cmd('文件','查看当前 Scope 完整历史录波（独立窗口）',w.open_full_history)
    cmd('视图','刷新快照一次',w.refresh_once,hint='F5')
    cmd('文件','完整录波另存为…',lambda:ux.archive_dialog(w))
    cmd('文件','导出原始 CSV…',lambda:w.request_analysis('csv'))
    cmd('编辑','复制可见波形区',lambda:copy_current(w),'copy','Ctrl+C')
    bar.addSeparator();cmd('坐标轴','全时段（仅时间轴）',w.full_time,'full','H');cmd('视图','全图（时间与幅值）',w.fit_all,hint='F / Home')
    cmd('坐标轴','自动 Y（当前可见时间）',w.auto_y,'ay','V')
    w.zoom_group=G.QActionGroup(w);w.zoom_group.setExclusive(True);w.zoom_actions={}
    for title,tag,axis in [('横向框选','zx',0),('纵向框选','zy',1),('矩形框选','box',2)]:
        a=cmd('坐标轴',title+'：图中右键拖动',lambda a=axis:w.arm_zoom(a),tag,str(axis+1));a.setCheckable(True)
        w.zoom_group.addAction(a);w.zoom_actions[axis]=a;a.setChecked(axis==w.zoom_mode)
    bar.addSeparator()
    for label,tag,widget,h in [('时间游标','x',w.cursors,'X'),('幅值游标','y',w.y_cursors,'Y')]:
        a=cmd('游标',label,widget.toggle,tag,h);a.setCheckable(True);widget.toggled.connect(a.setChecked)
    follow=menus['视图'].addAction('实时跟随\tSpace',w.follow.toggle);follow.setCheckable(True);w.follow.toggled.connect(follow.setChecked)
    for i,label in enumerate(('同轴叠加','每路一栏','自定义分组','独立窗口')):menus['视图'].addAction(label,lambda checked=False,n=i:w.mode.setCurrentIndex(n))
    menu=menus['视图'].addMenu('波形背景');menu.addAction('深色',lambda:w.set_background('#18212b'));menu.addAction('浅色',lambda:w.set_background('#f5f7fa'));menu.addAction('自定义…',w.choose_background)
    cmd('曲线','选中通道的样式…',lambda:edit_style(w));cmd('曲线','波形计算器…',w.open_calc,'calc')
    cmd('测量','区间统计…',w.measure,'stats','M')
    cmd('测量','用上升沿估算频率 / 周期…',lambda:w.request_analysis('frequency'));cmd('测量','FFT 分析 · 单边幅值谱…',lambda:w.request_analysis('fft'))
    cmd('曲线','两通道四则运算…',lambda:w.request_analysis('arithmetic'));cmd('帮助','鼠标与快捷键…',w.show_help)
    bar.setStyleSheet('QToolButton:checked {background:palette(highlight); border:1px solid palette(highlight); border-radius:3px;}')
def copy_current(w):
    plots=w.plots+[v.getPlotItem() for v in w.result_windows]
    if plots:w.copy_plot(w.last_plot if w.last_plot in plots else plots[0])
