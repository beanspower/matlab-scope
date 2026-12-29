"""H22 window-local input routing and in-place interval statistics controls."""
import math
from PySide6 import QtCore as C, QtWidgets as W
Qt=C.Qt

def copy_target(w,window,focus):
    # A selected table cell is data to copy, not a request for a screenshot.
    if focus is not None:
        item=focus
        while item is not None and item is not window:
            if isinstance(item,W.QTableView) and item.selectionModel() and item.selectionModel().hasSelection():return None
            item=item.parentWidget()
    pool=w.plots+[v.getPlotItem() for v in w.result_windows]
    for p in ([w.last_plot] if w.last_plot in pool else [])+pool:
        views=p.scene().views() if p.scene() else []
        if any(v.window() is window for v in views):return p
    # Detached-plot mode: main window hosts the toolbar, not the scene.
    if window is w and w.plots:return w.last_plot if w.last_plot in w.plots else w.plots[0]
    return None

def remove_selected_record(w):
    # Never infer a file to remove from the hidden row model or a stale current row.
    selected=w.tree.selectedItems()
    if len(selected)!=1:return False
    node=selected[0];paths=[]
    key=w.tree.channel(node)
    if key and key[0] in w.derived_paths:paths=[key[0]]
    for path,it in w.tree.nodes.items():
        if it is node:
            paths=[path];break
    if not paths:
        for rec,it in w.tree.records.items():
            if it is node:
                paths=[p for p in w.paths if p not in w.derived_paths and w.tree.generation(p)==rec];break
    if not paths or any(p not in w.paths for p in paths):return False
    if w.owned and any(p in (w.preview.primary,w.model_primary) for p in paths):
        w.statusBar().showMessage('当前 Scope 的主录波不能移除。',2500);return False
    for p in paths:
        if p in w.paths:w.remove_run(p)
    return True

def inline_stats(w,layout,columns):
    toggle=W.QToolButton();toggle.setText('统计指标与阈值');toggle.setCheckable(True)
    toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);toggle.setArrowType(Qt.ArrowType.RightArrow);layout.addWidget(toggle)
    panel=W.QWidget();grid=W.QGridLayout(panel);grid.setContentsMargins(4,0,4,4)
    boxes={}
    for i,(key,text) in enumerate(columns.items()):
        b=W.QCheckBox(text);boxes[key]=b;grid.addWidget(b,i//4,i%4)
    row=(len(columns)+3)//4
    lev=W.QLineEdit();lev.setPlaceholderText('自动：各通道最大 / 最小值的中点')
    grid.addWidget(W.QLabel('高低电平判定阈值'),row,0);grid.addWidget(lev,row,1,1,3)
    tip=W.QLabel();grid.addWidget(tip,row+1,0,1,4);tip.hide()
    layout.addWidget(panel);panel.hide()
    def sync():
        for k,b in boxes.items():
            block=C.QSignalBlocker(b);b.setChecked(k in w.stat_cols);del block
        lev.setText('' if w.threshold is None else str(w.threshold))
    def opened(on):
        if on:sync()
        panel.setVisible(on);toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
    toggle.toggled.connect(opened)
    def apply(*_):
        keys=[k for k,b in boxes.items() if b.isChecked()]
        try:
            t=float(lev.text()) if lev.text().strip() else None
            if t is not None and not math.isfinite(t):raise ValueError
        except ValueError:
            tip.setText('阈值必须是有限数值，或留空使用自动阈值。');tip.show();return
        if not keys:
            sync();tip.setText('至少保留一个统计指标。');tip.show();return
        tip.hide()
        if t==w.threshold and keys==w.stat_cols:return
        w.stat_cols=keys;w.threshold=t;w.schedule_stats(final=True);w.commit_layout()
    for b in boxes.values():b.toggled.connect(apply)
    delay=C.QTimer(lev);delay.setSingleShot(True);delay.setInterval(180);delay.timeout.connect(apply)
    lev.textEdited.connect(lambda *_:delay.start());lev.editingFinished.connect(lambda:(delay.stop(),apply()))
    sync();w.stats_options_toggle=toggle;w.stats_columns_boxes=boxes;w.stats_threshold_edit=lev;w.stats_options_refresh=sync
