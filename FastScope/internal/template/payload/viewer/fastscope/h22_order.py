"""H22 presentation ordering; never reorder data rows, samples, cursor pairs or X links."""
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
Qt=C.Qt

def valid(value):
    if not isinstance(value,list):return []
    return list(dict.fromkeys(s for s in value if isinstance(s,str) and s and len(s)<=1024))

def names(w,model=False):
    live=[w.table.item(i,2).text().strip() or '1' for i,(path,ch) in enumerate(w.keys)
          if not model or path==w.model_primary]
    if getattr(w,'preview',None):
        live.extend(w.preview.conf(k)[1] for k in w.preview.items)
    return list(dict.fromkeys(live))

def serial(w,model=False):
    present=names(w,model);available=set(present)
    old=[s for s in getattr(w,'group_order',()) if s in available]
    return list(dict.fromkeys(old+present))

def sorted_groups(w,groups):
    order=getattr(w,'group_order',[])
    rank={name:i for i,name in enumerate(order)}
    return sorted(groups.items(),key=lambda pair:rank.get(pair[0],len(rank)))

def rename(w,old,new):
    seq=getattr(w,'group_order',[])
    if old not in seq:return
    if new in seq:w.group_order=[g for g in seq if g!=old]
    else:w.group_order=[new if g==old else g for g in seq]

def step(w,name,direction):
    keys=[k for k,p in sorted_groups(w,w.group_plots)]
    if name not in keys:return
    i=keys.index(name)+direction
    if 0<=i<len(keys):move(w,name,keys[i])

def move(w,source,target):
    plots=w.group_plots
    if source==target or source not in plots or target not in plots:return
    order=serial(w);index=order.index(target);order.remove(source);order.insert(index,source)
    apply_order(w,order)

def apply_order(w,order):
    current=serial(w)
    if len(order)!=len(current) or set(order)!=set(current) or list(order)==current:return
    w.group_order=list(order);plots=w.group_plots
    if not plots:w.commit_layout();return
    # Keep PlotItems alive and in their original scene; they retain all X links,
    # manual Y zooms, cursors, curves and the chosen routing master. Only the
    # grid cell changes. Maintain 0.13.7 GraphicsLayout bookkeeping for clear().
    grid=w.graphics.ci
    for p in plots.values():grid.layout.removeItem(p)
    rows=sorted_groups(w,plots);w.group_edges=(rows[0][0],rows[-1][0])
    for i,(k,p) in enumerate(rows):
        grid.layout.addItem(p,i,0);grid.items[p]=[(i,0)];grid.rows[i][0]=p
        p.group_header.update()
    grid.layout.activate();w.graphics.viewport().update();w.invalidate();w.commit_layout()

def dialog(w,name=None):
    order=serial(w)
    if not order:return
    d=W.QDialog(w);d.setWindowTitle('组排序');box=W.QVBoxLayout(d)
    box.addWidget(W.QLabel('从上到下排列各组。拖动组名，或选中后使用箭头。'))
    items=W.QListWidget();items.addItems(order);box.addWidget(items)
    items.setDragDropMode(W.QAbstractItemView.DragDropMode.InternalMove)
    items.setDefaultDropAction(Qt.DropAction.MoveAction)
    items.setCurrentRow(order.index(name) if name in order else 0)
    btns=W.QHBoxLayout();box.addLayout(btns)
    def shift(step):
        i=items.currentRow();j=i+step
        if i>=0 and 0<=j<items.count():items.insertItem(j,items.takeItem(i));items.setCurrentRow(j)
    for label,delta in [('↑ 上移',-1),('↓ 下移',1)]:
        b=W.QPushButton(label);b.setAutoDefault(False);b.clicked.connect(lambda _,n=delta:shift(n));btns.addWidget(b)
    buttons=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel)
    box.addWidget(buttons);buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject)
    try:
        if d.exec()==W.QDialog.DialogCode.Accepted:
            apply_order(w,[items.item(i).text() for i in range(items.count())])
    finally:d.deleteLater()

def plot_menu(w,menu,first,plot):
    a=G.QAction('组排序…',menu);menu.insertAction(first,a)
    def state():a.setEnabled(len(serial(w))>=2)
    menu.aboutToShow.connect(state)
    a.triggered.connect(lambda _=False:dialog(w,next((k for k,p in w.group_plots.items() if p is plot),None)))

def slot(plots,pos):
    if not plots:return None
    rects=[p.sceneBoundingRect() for _,p in plots]
    if not min(r.left() for r in rects)<=pos.x()<=max(r.right() for r in rects):return None
    if pos.y()<rects[0].top()-12 or pos.y()>rects[-1].bottom()+12:return None
    i=next((i for i,r in enumerate(rects) if pos.y()<=r.center().y()),len(rects))
    y=rects[0].top()+2 if i==0 else rects[-1].bottom()-2 if i==len(rects) else (rects[i-1].bottom()+rects[i].top())*.5
    return i,y

def drop_target(rows,source,pos):
    """Describe a real visible-order change: (line Y, stable anchor name, after).
    Read plot geometry only; never traverse channels or serialize layout on hover.
    The two gaps next to the source map to its same index after removing it.
    """
    hit=slot(rows,pos)
    if hit is None:return None
    i,y=hit
    src=next((j for j,(key,_) in enumerate(rows) if key==source),None)
    if src is None or i in (src,src+1):return None
    after=i==len(rows)
    return y,rows[-1 if after else i][0],after

def slot_order(w,source,target):
    order=serial(w);_,anchor,after=target
    if source not in order or anchor not in order or source==anchor:return order
    order.remove(source);order.insert(order.index(anchor)+int(after),source);return order

class Header(W.QGraphicsWidget):
    """H23: transparent hit area at the existing, rotated AxisItem.label.
    
    Deliberately *not* in a graphics layout: no extra row, axis width, or
    duplicated title.  The axis itself continues to paint the group name.
    """
    def __init__(self,w,p,name):
        axis=p.getAxis('left');super().__init__(axis);self.axis=axis
        self.w=w;self.name=name;self.hover=False;self.press=None;self.hit='';self.target=None
        self.setAcceptHoverEvents(True);self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton|Qt.MouseButton.RightButton)
        self.overlay=[];self.dragging=False;self.rpress=None;self.setFlag(W.QGraphicsItem.GraphicsItemFlag.ItemIsFocusable,True)
        self.setZValue(4)
        self.setToolTip('拖动此组名可排序；点击 ↑ / ↓ 移动一组')
        p.group_header=self
        # AxisItem.resizeEvent centres its native text after a size change.
        # Theme, unit autoscaling, DPI and fonts can change its geometry too.
        axis.geometryChanged.connect(self.place)
        axis.label.xChanged.connect(self.place);axis.label.yChanged.connect(self.place)
        axis.label.document().documentLayout().documentSizeChanged.connect(self.place)
        self.place()
    def place(self,*_):
        a=self.axis
        if a.label is None:return
        r=a.rect();text=a.label.mapRectToParent(a.label.boundingRect()).normalized()
        if r.height()<1 or r.width()<1:return
        # Horizontal hit area is ONLY the label strip, never the tick column.
        left=max(r.left(),text.left());right=min(r.right(),text.right())
        if right<=left:return
        # For very long names the arrows stay in this plot, never overlap 
        # adjacent groups. Shorter names have arrows just outside their text.
        h=min(17.,r.height()/3.)
        top=max(r.top(),text.top()-h);bottom=min(r.bottom(),text.bottom()+h)
        if bottom<=top:return
        self.arrow_height=min(h,(bottom-top)/3.)
        self.setGeometry(C.QRectF(left,top,right-left,bottom-top))
    def action(self,pos):
        if pos.y()<self.arrow_height:return 'up'
        if pos.y()>=self.rect().height()-self.arrow_height:return 'down'
        return 'drag'
    def enabled(self,which):
        first,last=getattr(self.w,'group_edges',(None,None))
        return first!=last and self.name!=(first if which=='up' else last)
    def paint(self,p,opt,widget=None):
        r=self.rect()
        if not self.hover or not hasattr(self,'arrow_height'):return
        bg=G.QColor(self.w.background)
        fg=G.QColor('#23303b' if bg.lightnessF()>.56 else '#d7e2ec')
        h=self.arrow_height
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing,True)
        for kind,y,direction in [('up',0,-1),('down',r.height()-h,1)]:
            c=G.QColor(fg);c.setAlpha(255 if self.enabled(kind) else 80)
            rect=C.QRectF(0,y,r.width(),h);p.fillRect(rect,bg)
            cpt=rect.center();x,cy=cpt.x(),cpt.y();n=min(4.,r.width()/3.,h/3.)
            p.setPen(G.QPen(c,1.6));p.drawLine(C.QPointF(x,cy-direction*n),C.QPointF(x,cy+direction*n))
            for dx in (-n,n):p.drawLine(C.QPointF(x+dx,cy),C.QPointF(x,cy+direction*n))
    def hoverEnterEvent(self,e):
        self.hover=True;self.update();e.accept()
    def hoverLeaveEvent(self,e):
        self.hover=False;self.update();e.accept()
    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            self.rpress=e.screenPos();e.accept();return
        if e.button()!=Qt.MouseButton.LeftButton:e.ignore();return
        self.clear_drag();self.press=e.scenePos();self.hit=self.action(e.pos());self.setFocus()
        if self.hit=='drag':self.feedback(None)
        e.accept()
    def rows(self):return sorted_groups(self.w,self.w.group_plots)
    def clear_drag(self):
        self.press=None;self.hit='';self.dragging=False
        while self.overlay:
            item=self.overlay.pop()
            if item.scene():item.scene().removeItem(item)
    def feedback(self,dest):
        p=self.w.group_plots.get(self.name)
        if p is None:return
        if not self.overlay:
            frame=W.QGraphicsRectItem();marker=W.QGraphicsLineItem()
            pen=G.QPen(G.QColor('#419eff'),3);pen.setCosmetic(True);frame.setPen(pen);frame.setBrush(G.QColor(62,155,255,27))
            pen=G.QPen(G.QColor('#ffae29'),4);pen.setCosmetic(True);marker.setPen(pen)
            for i,item in enumerate((frame,marker)):
                item.setAcceptedMouseButtons(Qt.MouseButton.NoButton);item.setAcceptHoverEvents(False)
                item.setZValue(10000+i);self.scene().addItem(item)
            self.overlay=[frame,marker]
        frame,marker=self.overlay;r=p.sceneBoundingRect().adjusted(2,2,-2,-2);frame.setRect(r)
        marker.setVisible(dest is not None)
        if dest:
            y=dest[0];marker.setLine(r.left(),y,r.right(),y)
    def mouseMoveEvent(self,e):
        if self.press is not None and self.hit=='drag' and (self.dragging or (e.scenePos()-self.press).manhattanLength()>=W.QApplication.startDragDistance()):
            self.dragging=True;self.feedback(drop_target(self.rows(),self.name,e.scenePos()))
            vp=self.w.scroll.viewport();pos=vp.mapFromGlobal(e.screenPos());sb=self.w.scroll.verticalScrollBar()
            if 0<=pos.y()<18:sb.setValue(sb.value()-sb.singleStep())
            elif vp.height()-18<pos.y()<=vp.height():sb.setValue(sb.value()+sb.singleStep())
        e.accept()
    def sceneEvent(self,e):
        if e.type()==C.QEvent.Type.UngrabMouse and hasattr(self,'overlay'):self.clear_drag()
        return super().sceneEvent(e)
    def keyPressEvent(self,e):
        if e.key()==Qt.Key.Key_Escape and self.press is not None:self.clear_drag();e.accept()
        else:super().keyPressEvent(e)
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            if self.rpress is not None and (e.screenPos()-self.rpress).manhattanLength()<W.QApplication.startDragDistance():
                m=W.QMenu(self.w);a=m.addAction('组排序…');a.setEnabled(len(serial(self.w))>=2)
                a.triggered.connect(lambda _=False:dialog(self.w,self.name));m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);m.popup(e.screenPos())
            self.rpress=None;e.accept();return
        hit=self.hit;press=self.press;drag=self.dragging;self.clear_drag()
        if press is not None:
            if hit=='drag' and (drag or (e.scenePos()-press).manhattanLength()>=W.QApplication.startDragDistance()):
                dest=drop_target(self.rows(),self.name,e.scenePos())
                if dest is not None:apply_order(self.w,slot_order(self.w,self.name,dest))
            elif hit in ('up','down') and self.rect().contains(e.pos()) and self.action(e.pos())==hit and self.enabled(hit):
                step(self.w,self.name,-1 if hit=='up' else 1)
        e.accept()
