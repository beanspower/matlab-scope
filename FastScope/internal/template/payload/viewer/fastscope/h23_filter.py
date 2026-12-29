"""H23: compact, accessible X-cursor readout picker in its Channel column header."""
from PySide6 import QtCore as C, QtWidgets as W
from . import h21_measure as mx

Qt=C.Qt


class ReadoutHeader(W.QHeaderView):
    def __init__(self,scope,table):
        super().__init__(Qt.Orientation.Horizontal,table)
        self.scope=scope
        # Only this section is a control; the values' headers stay unchanged.
        self.pick=W.QToolButton(self.viewport())
        self.pick.setObjectName('xReadoutChannelFilter')
        self.pick.setText('通道 ▾');self.pick.setAutoRaise(True)
        self.pick.setAccessibleName('筛选 X 游标读数通道')
        self.pick.setToolTip('筛选 X 游标读数通道（不改变波形显隐或区间统计）')
        self.pick.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.pick.clicked.connect(self.open_filter)
        self.sectionResized.connect(self.position_button)
        self.geometriesChanged.connect(self.position_button)
        self.popup=None

    def position_button(self,*_):
        # Keep the actual column resize grip available at its right edge.
        if self.count():
            self.pick.setGeometry(self.sectionViewportPosition(0)+1,1,
                                  max(0,self.sectionSize(0)-4),max(0,self.height()-2))

    def showEvent(self,event):
        super().showEvent(event);self.position_button()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'pick'):self.position_button()

    def open_filter(self):
        if self.popup is not None and self.popup.isVisible():return
        w=self.scope
        def current():
            ids=mx.identities(w)
            return [(k,ids[k]) for k in w.keys if k in ids]
        initial=current()
        on=set(mx.selected(w,'x'))
        menu=W.QMenu(self.pick);self.popup=menu
        # All items, including invisible waveforms and previously unchecked
        # channels, come from current topology, not the filtered readout rows.
        content=W.QWidget();box=W.QVBoxLayout(content)
        find=W.QLineEdit();find.setPlaceholderText('搜索通道名称或记录');find.setClearButtonEnabled(True)
        find.setAccessibleName('搜索读数通道');box.addWidget(find)
        opts=W.QListWidget();opts.setUniformItemSizes(True)
        opts.setAccessibleName('X 游标读数通道');box.addWidget(opts)
        rows={key:i for i,key in enumerate(w.keys)}
        for key,ident in initial:
            title=w.alias[key[0]]+' · '+(w.table.item(rows[key],0).text().strip() or str(key[1]))
            item=W.QListWidgetItem(title,opts)
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            item.setData(Qt.ItemDataRole.UserRole,ident)
            item.setToolTip(title+'\n'+str(key[1]))
            item.setCheckState(Qt.CheckState.Checked if key in on else Qt.CheckState.Unchecked)
        shortcuts=W.QHBoxLayout();box.addLayout(shortcuts)
        yes=W.QPushButton('全选');no=W.QPushButton('清空')
        for b in (yes,no):shortcuts.addWidget(b)
        def edit(value):
            for i in range(opts.count()):
                item=opts.item(i)
                if not item.isHidden():item.setCheckState(value)
        yes.clicked.connect(lambda:edit(Qt.CheckState.Checked))
        no.clicked.connect(lambda:edit(Qt.CheckState.Unchecked))
        def search(text):
            s=text.strip().casefold()
            for i,(k,_) in enumerate(initial):
                it=opts.item(i);it.setHidden(s not in (it.text()+' '+str(k[1])).casefold())
            yes.setText('全选匹配项' if s else '全选')
            no.setText('清空匹配项' if s else '清空')
        find.textChanged.connect(search)
        buttons=W.QDialogButtonBox();apply=buttons.addButton('确定',W.QDialogButtonBox.ButtonRole.AcceptRole)
        cancel=buttons.addButton('取消',W.QDialogButtonBox.ButtonRole.RejectRole);box.addWidget(buttons)
        def commit():
            # Don't apply a stale popup to a new live run/topology.
            if current()!=initial:
                menu.close();w.statusBar().showMessage('通道已更新，请重新选择读数通道。',3000);return
            w.measure_choices['x']={ident for i,(_,ident) in enumerate(initial)
                                     if opts.item(i).checkState()==Qt.CheckState.Checked}
            menu.close()
            w.points.setRowCount(0);w.request_cursor_read();w.commit_layout()
        apply.clicked.connect(commit);cancel.clicked.connect(menu.close)
        content.setMinimumWidth(230);opts.setMinimumHeight(100)
        geo=self.pick.screen().availableGeometry();content.resize(min(320,geo.width()),min(330,geo.height()))
        action=W.QWidgetAction(menu);action.setDefaultWidget(content);menu.addAction(action)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.aboutToHide.connect(lambda:setattr(self,'popup',None))
        menu.popup(self.pick.mapToGlobal(C.QPoint(0,self.pick.height())))
        find.setFocus()
