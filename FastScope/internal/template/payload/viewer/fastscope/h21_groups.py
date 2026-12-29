"""Channel group edits operate on display metadata only; no Qt tree nodes move."""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
Qt=C.Qt
Btn=W.QMessageBox.StandardButton

class GroupTreeMixin:
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._gpress=None
        self._drop_at=None

    def _gkey(self,it):
        k=self.channel(it)
        return tuple(k) if k else self.w.preview.key(it)

    def _group_map(self):
        w=self.w
        out={key:(w.table.item(i,2).text().strip() or '1') for i,key in enumerate(w.keys)}
        out.update((k,w.preview.conf(k)[1]) for k in w.preview.items)
        return out

    def _group_apply(self,values,group_mode=False):
        # Use the legacy row model as the source of truth. Commit one rebuild/save.
        w=self.w;w.tree_busy=True
        try:
            for i,k in enumerate(w.keys):
                if k in values:w.table.item(i,2).setText(values[k])
            for k in w.preview.items:
                if k in values:w.preview.change(k,1,values[k])
        finally:w.tree_busy=False
        if group_mode and w.mode.currentIndex()!=2:w.mode.setCurrentIndex(2)
        else:w.rebuild()
        w.commit_layout()

    def edit_item(self,it,col):
        key=self._gkey(it)
        if col!=2 or key is None:return super().edit_item(it,col)
        before=self._group_map()
        if key not in before:return
        old=before[key];new=it.text(col).strip() or '1'
        if new==old:
            if it.text(col)!=old:
                with C.QSignalBlocker(self):it.setText(col,old)
            return
        # Restore the source cell before a nested modal event loop. refresh()/rerun
        # may run while the prompt is open; never apply stale rows afterwards.
        with C.QSignalBlocker(self):it.setText(col,old)
        if len(new)>1024:
            self.w.statusBar().showMessage('组名不能超过 1024 个字符',3000);return
        members=[k for k,v in before.items() if v==old]
        change=[key]
        if len(members)>1:
            ans=W.QMessageBox.question(self,'组名变更',
                f'组「{old}」包含 {len(members)} 个通道。是否将整组改名为「{new}」？\n是：整组改名；否：仅移动当前通道。',
                Btn.Yes|Btn.No|Btn.Cancel,Btn.Cancel)
            if ans==Btn.Yes:change=members
            elif ans!=Btn.No:return
        if new in before.values() and len(change)==len(members):
            if W.QMessageBox.question(self,'合并已有组',f'组「{new}」已存在，是否将「{old}」合并到该组？',
                                      Btn.Yes|Btn.No,Btn.No)!=Btn.Yes:return
        if before!=self._group_map():
            self.w.statusBar().showMessage('通道或组已变化，本次修改未执行',2500);return
        if len(change)==len(members):
            from .h22_order import rename
            rename(self.w,old,new)
        self._group_apply({k:new for k in change})

    def _drag_merge(self,sources,target):
        w=self.w
        groups=self._group_map()
        if target not in groups or not sources or not all(k in groups for k in sources):return
        # Match the destination's *displayed group name* in all four layout
        # modes. Never rename unrelated groups or infer a group from row order.
        dest=groups[target];changes={k:dest for k in sources if groups[k]!=dest}
        if changes or w.mode.currentIndex()!=2:self._group_apply(changes,True)

    def mousePressEvent(self,e):
        self._drop_at=None;self._gpress=None
        pos=e.position().toPoint();key=self._gkey(self.itemAt(pos))
        if key and self.columnAt(pos.x())==0 and e.button()==Qt.MouseButton.LeftButton:
            held=tuple(k for k in (self._gkey(it) for it in self.selectedItems()) if k is not None)
            super().mousePressEvent(e)
            if key not in held or e.modifiers()!=Qt.KeyboardModifier.NoModifier:
                held=tuple(k for k in (self._gkey(it) for it in self.selectedItems()) if k is not None)
            if key in held:self._gpress=(pos,held,False)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        press=self._gpress
        if not press or not (e.buttons() & Qt.MouseButton.LeftButton):return super().mouseMoveEvent(e)
        start,keys,drag=press;pos=e.position().toPoint()
        if not drag and (pos-start).manhattanLength()<W.QApplication.startDragDistance():return
        self._gpress=(start,keys,True)
        if pos.y()<12 or pos.y()>self.viewport().height()-12:
            sb=self.verticalScrollBar();sb.setValue(sb.value()+(-1 if pos.y()<12 else 1))
        it=self.itemAt(pos);dest=self._gkey(it);self._drop_at=dest if dest and dest not in keys else None
        self.viewport().setCursor(Qt.CursorShape.DragMoveCursor if self._drop_at else Qt.CursorShape.ForbiddenCursor)
        if self._drop_at:self.w.statusBar().showMessage(f'松开将 {len(keys)} 个通道移入「{it.text(0)}」所在组',1300)
        self.viewport().update();e.accept()

    def paintEvent(self,e):
        super().paintEvent(e)
        key=self._drop_at
        if not key:return
        it=self.items.get(key) or self.w.preview.items.get(key)
        if it is None:return
        r=self.visualItemRect(it);r.setLeft(1);r.setRight(self.viewport().width()-2)
        p=G.QPainter(self.viewport());color=self.palette().color(G.QPalette.ColorRole.Highlight)
        p.setPen(G.QPen(color,2));color.setAlpha(55);p.setBrush(color);p.drawRect(r.adjusted(1,1,-1,-1));p.end()

    def mouseReleaseEvent(self,e):
        press=self._gpress
        if e.button()==Qt.MouseButton.LeftButton and press:
            self._gpress=None
            if press[2]:
                dest=self._gkey(self.itemAt(e.position().toPoint()))
                self._drop_at=None;self.viewport().unsetCursor();self.viewport().update()
                self.setState(W.QAbstractItemView.State.NoState)
                if dest and dest not in press[1]:self._drag_merge(press[1],dest)
                e.accept();return
        super().mouseReleaseEvent(e)
