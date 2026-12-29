"""Stopped-model signal metadata. Never register preview rows as sampled channels."""
import json, os, tempfile, re
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
from . import h8_ui as ui
Qt=C.Qt
ROLE=int(Qt.ItemDataRole.UserRole)+1

def automatic_placeholder(name,port=None,element=None):
    if not isinstance(name,str):return False
    m=re.fullmatch(r'未命名信号 ?\(P([1-9][0-9]*)\)(?:\[([1-9][0-9]*)\])?(\.Re|\.Im)?',name)
    return bool(m and (port is None or int(m[1])==port) and (element is None or m[2] is None or int(m[2])==((element+1)//2 if m[3] else element)))

def valid_ports(obj):
    if not isinstance(obj,dict):return None
    rows=obj.get('ports')
    if not isinstance(rows,list) or len(rows)>128:return None
    if any(not isinstance(row,list) for row in rows) or sum(map(len,rows))>8192:return None
    if any(not isinstance(n,str) or not n.strip() or len(n)>1024 or any(ord(c)<32 or ord(c)==127 for c in n) for row in rows for n in row):return None
    return tuple(tuple(s.strip() for s in row) for row in rows)

class Preview:
    def __init__(self,w):
        self.w=w;self.spec=();self.named=False;self.root=None;self.node=None;self.items={};self.prefs={};self.primary=None;self.fresh=False;self.directory=None;self.base={};self.capture=None
    def bridge(self,path):
        if not self.w.owned or not path:return
        p=Path(path)
        if not p.is_absolute() or p.is_symlink() or not (p/'layout.enabled').is_file() or (p/'manifest.json').exists():return
        self.directory=p
        for fn in ('layout.current.json','layout.initial.json'):
            f=p/fn
            if not f.is_file() or f.is_symlink() or f.stat().st_size>1048576:continue
            try:
                data=json.loads(f.read_text(encoding='utf-8-sig'))
                if data.get('format')!='FastScopeLayout1':continue
                self.base=data;self.w.apply_layout(data);break
            except (AttributeError,OSError,ValueError,TypeError,KeyError,IndexError):pass
    def persist(self):
        if self.w.paths or self.directory is None or self.w.opening or self.w.restoring:return
        target=self.directory/'layout.current.json';tmp=None
        if target.is_symlink():return
        try:
            if target.exists():
                if target.stat().st_size>1048576 or json.loads(target.read_text(encoding='utf-8-sig')).get('format')!='FastScopeLayout1':return
            data=self.w.layout_data()
            if not self.named:
                # Await topology; don't destroy the last saved model before it arrives.
                for k in ('records','styles','axis_y','y_positions','captured_slots','pending_channels'):
                    if k in self.base:data[k]=self.base[k]
            encoded=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode('utf-8')
            if len(encoded)>1048576:raise ValueError('布局超过 1 MiB')
            with tempfile.NamedTemporaryFile(dir=self.directory,prefix='.fs-preview-',delete=False) as f:
                tmp=Path(f.name);f.write(encoded);f.flush();os.fsync(f.fileno())
            os.replace(tmp,target);self.base=data
        except (AttributeError,OSError,ValueError) as e:self.w.statusBar().showMessage('预览布局保存失败：'+str(e))
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    def configure(self,n):
        # Physical count is NOT wiring. In particular, never manufacture Pn rows.
        if self.named and n<len(self.spec):
            self.names({'ports':[list(row) for row in self.spec[:n]],'capture':None});return
        self.refresh()
    def attested(self,path):
        c=self.capture
        if path!=self.primary or c is None or self.w.run_ids.get(path)!=c[0] or not c[0]:return None
        return c[1]
    def active(self):
        # Attested ports keep their exact compiled identity and element count;
        # unresolved static previews may otherwise collapse a vector/Mux.
        path=self.primary;slots=self.w.wire_slots.get(path,{});att=self.attested(path)
        active=[]
        for p,row in enumerate(self.spec,1):
            if row and att is not None and p<=len(att) and att[p-1]:
                compiled=[k for k in slots if k[0]==p]
                if compiled:active.extend(compiled);continue
            active.extend((p,i,n) for i,n in enumerate(row,1))
        return active
    def measured(self,path,channels):
        if path!=self.primary:return list(channels)
        slots=self.w.wire_slots.get(path,{});wired=self.w.wired.get(path,())
        if self.fresh or not self.named:
            # Fresh compiler captures expand actual connected vectors. The
            # capture may still contain a default sample for an unwired port.
            return [ch for (p,i,n),ch in slots.items() if not (p<=len(wired) and wired[p-1] is False or
                    self.fresh and self.named and (p>len(wired) or wired[p-1] is None) and p<=len(self.spec) and not self.spec[p-1])]

        att=self.attested(path)
        def proven(k):
            port=k[0]-1
            if port<len(wired) and wired[port] is False:return False
            if self.capture is not None:
                return att is not None and port<len(att) and att[port]
            return not k[2].startswith('未命名信号')
        return [slots[k] for k in self.active() if k in slots and proven(k)]
    def names(self,obj):
        spec=valid_ports(obj)
        if spec is None:return
        c=obj.get('capture')
        capture=None
        if isinstance(c,dict):
            rid=c.get('run_id');flags=c.get('unchanged')
            capture=(rid,tuple(flags)) if isinstance(rid,str) and len(rid)<=128 and rid and isinstance(flags,list) and len(flags)==len(spec) and all(type(v) is bool for v in flags) else ('',())
        elif 'capture' in obj:capture=('',())
        if self.named and self.spec==spec and not self.fresh and self.capture==capture:return
        self.capture=capture
        self.spec=spec;self.named=True;self.fresh=False;w=self.w;w.configured_ports=len(spec);active=set(self.active())
        self.prefs={k:v for k,v in self.prefs.items() if k in active}
        # Reuse a previous compiled display preference only if its original slot
        # and name match. Never use a saved display alias to identify a wire.
        doc=self.base
        if not w.paths and isinstance(doc,dict):
            maps=doc.get('captured_slots',[]);records=doc.get('records',[]);styles=doc.get('styles',[])
            if maps and records and isinstance(maps[0],list) and isinstance(records[0],dict):
                for r in maps[0]:
                    if not isinstance(r,list) or len(r)!=4:continue
                    p,i,n,ch=r
                    if type(p)!=int or type(i)!=int or not isinstance(n,str) or not isinstance(ch,str):continue
                    conf=records[0].get(ch)
                    if (p,i,n) in active and isinstance(conf,list) and len(conf)==3 and type(conf[0])==bool and isinstance(conf[1],str) and isinstance(conf[2],str):
                        st=styles[0].get(ch,{}) if styles and isinstance(styles[0],dict) else {}
                        self.prefs.setdefault((p,i,n),[*conf,ui.style(st) if isinstance(st,dict) and st else {}])
        if self.primary in w.paths:
            w.refresh_attested_captions(self.primary)
            w.reconcile_current(self.primary)
        else:self.refresh()
        w.commit_layout()
    def key(self,it):
        k=it.data(0,ROLE) if it is not None else None
        return tuple(k) if k else None
    def conf(self,k):
        return self.prefs.get(k,[True,str(k[0]) if k[1]==1 else f'{k[0]}.{k[1]}',k[2],{}]).copy()
    def change(self,k,col,val):
        v=self.conf(k);v[col]=val;self.prefs[k]=v
    def serial(self):
        active=None if not self.named or self.fresh else set(self.active())
        return [[*k,*v] for k,v in self.prefs.items() if active is None or k in active]
    def load(self,data):
        if not isinstance(data,list) or len(data)>8192:return
        active=set(self.active())
        for entry in data:
            if not isinstance(entry,list) or len(entry)!=7:continue
            p,i,n,on,g,label,st=entry
            if type(p)!=int or type(i)!=int or not 1<=p<=128 or not 1<=i<=8192:continue
            if type(on)!=bool or not all(isinstance(x,str) and len(x)<=1024 for x in (n,g,label)) or not isinstance(st,dict):continue
            if not self.named or self.fresh or (p,i,n) in active:self.prefs.setdefault((p,i,n),[on,g,label,ui.style(st) if st else {}])
    def transfer(self,path):
        w=self.w;slots=w.wire_slots.get(path,{})
        displayed=set(w.paths.get(path,()));matched=[(k,ch) for k,ch in slots.items() if k in self.prefs and ch in displayed]
        if not matched:return
        lookup={k:i for i,k in enumerate(w.keys)}
        w.tree_busy=True
        try:
            for k,ch in matched:
                on,g,label,st=self.prefs.pop(k);row=lookup[path,ch]
                w.table.item(row,0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                w.table.item(row,0).setText(w.default_name(path,ch) if label==k[2] else label);w.table.item(row,2).setText(g)
                if st:w.styles[path,ch]=ui.style(st)
        finally:w.tree_busy=False
        w.rebuild();w.commit_layout()
    def refresh(self):
        w=self.w;t=w.tree
        if not w.owned or (not self.named and w.configured_ports is None):return
        b=C.QSignalBlocker(t)
        p=self.primary;actual=t.nodes.get(p);slots=w.wire_slots.get(p,{})
        if actual is None and w.paths:
            if p not in w.paths and not self.root:return
            # During a rerun rebuild do not attach model metadata to a comparison.
            if p in w.paths:return
        if actual is not None and self.root:
            t.takeTopLevelItem(t.indexOfTopLevelItem(self.root));self.root=None;self.node=None;self.items={}
        if actual is None:
            if self.root is None:
                self.root=W.QTreeWidgetItem(t,['仿真记录 · 等待仿真','','']);self.root.setExpanded(True)
                self.node=W.QTreeWidgetItem(self.root,['Scope','','']);self.node.setExpanded(True);self.items={}
            par=self.node
        else:
            if self.node is not actual:self.items={}
            par=self.node=actual
        w.config_node=par
        # Only an exact source slot/name can expose a previously sampled curve.
        sampled=set(w.paths.get(p,()))
        wanted=[] if not self.named or (actual is not None and self.fresh) else [k for k in self.active() if k not in slots or slots[k] not in sampled]
        want=set(wanted)
        for k in list(self.items):
            if k not in want:par.removeChild(self.items.pop(k))
        for k in wanted:
            it=self.items.get(k)
            if it is None:
                it=W.QTreeWidgetItem(par);it.setData(0,ROLE,k);it.setFlags(it.flags()|Qt.ItemFlag.ItemIsEditable);self.items[k]=it
            on,g,label,_=self.conf(k)
            it.setText(0,label);it.setText(2,g);it.setIcon(1,t.icons['eye' if on else 'off'])
            it.setForeground(0,G.QBrush(G.QColor('#788b9d')))
            it.setToolTip(0,'等待仿真 · P%d[%d] · %s\n仅接线预览，无采样数据'%(k[0],k[1],k[2]))
            it.setText(3,'等待仿真');it.setToolTip(1,'下次仿真显示' if on else '下次仿真隐藏')
        if actual:
            for k,ch in slots.items():
                it=t.items.get((p,ch))
                if it is not None:
                    it.setText(3,'上次录波' if self.named and not self.fresh else '')
                    if self.named and not self.fresh:it.setToolTip(0,'对应上次录波 · P%d[%d] · %s\n'%k+w.channel_tooltip(p,ch))
        if actual is None and not w.paths:
            w.set_stage('等待仿真 · '+str(len(wanted))+' 路接线预览',False)
            w.statusBar().showMessage('等待开始仿真，当前没有波形数据。' if wanted else ('当前无已连接信号。' if self.named else '正在读取模型实际接线…'))
        if actual is None or wanted:
            for node in (par,par.parent()):
                leaves=t.leaves(node);active=sum(t.is_on(x) for x in leaves)
                node.setIcon(1,t.icons['off' if not active else 'eye' if active==len(leaves) else 'half'])
        if self.named and not self.fresh:
            # Mix sampled and waiting rows in physical/Mux order, without
            # disturbing an unchanged selection on ordinary display rebuilds.
            ordered=[self.items.get(k) or t.items.get((p,slots.get(k))) for k in self.active()]
            for pos,it in enumerate(x for x in ordered if x is not None):
                at=par.indexOfChild(it)
                if at>=0 and at!=pos:
                    sel=it.isSelected();par.takeChild(at);par.insertChild(pos,it);it.setSelected(sel)
        t.setColumnHidden(3,not (wanted or (actual and self.named and not self.fresh)))
