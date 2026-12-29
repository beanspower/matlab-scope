"""Choose open Scope peers using a MATLAB cohort or validated recording location.
The live roster is separate from recording manifests, historical data and the X-range stream.
"""
import json, os, re, stat, tempfile, time, uuid
from pathlib import Path
from PySide6 import QtCore as C, QtWidgets as W
from .h13_sync import RangeBus

UUID=re.compile(r'[0-9a-f]{32}\Z')
Qt=C.Qt
LEGACY='0'*32

def valid(s): return isinstance(s,str) and bool(UUID.fullmatch(s))
def clean(s): return ' '.join(str(s or '').split())[:1024]
def read(path,limit):
    try:
        st=path.lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&1024 or st.st_size>limit:return None
        with path.open('rb') as fp:data=fp.read(limit+1)
        return json.loads(data) if len(data)<=limit else None
    except (OSError,TypeError,ValueError,RecursionError):return None

def write(path,value):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix='.fs-',delete=False) as f:
            tmp=Path(f.name);json.dump(value,f,ensure_ascii=False,separators=(',',':'))
        os.replace(tmp,path)
    finally:
        if tmp:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass

STAMP=re.compile(r'[0-9]{6}_[0-9]{6}(?:_[0-9]+)?\Z')
RID=re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z')

def recording_key(path,rid):
    # paths are resolved by open_run; inspect only successful Backend.open results.
    # H14+ creates one exclusive parent per simulation, including collision suffix.
    # Equal leaf timestamps in different roots are NOT equivalent. An arbitrary
    # manifest field must never be able to nominate an existing IPC directory.
    p=Path(path);known_id=isinstance(rid,str) and bool(RID.fullmatch(rid))
    owner_marker=p/'layout.enabled'
    if STAMP.fullmatch(p.parent.name) and (p.parent.parent.name.lower()=='fastscoperuns' or
            (known_id and owner_marker.is_file() and not owner_marker.is_symlink())):
        text='generation:'+os.path.normcase(str(p.parent))
        return uuid.uuid5(uuid.NAMESPACE_URL,'FastScope/H24/'+text).hex,True
    if known_id:
        text='record:'+os.path.normcase(str(p))+':'+rid.lower()
        return uuid.uuid5(uuid.NAMESPACE_URL,'FastScope/H24/'+text).hex,False
    return None,False

class Peer:
    def __init__(self,token):
        p=RangeBus(token);self.token=token;self.id=p.id;self.directory=p.dir;p.close()
        self.card=self.directory/('peer-'+self.id+'.json')
        self.lease=C.QLockFile(str(self.card.with_suffix('.lock')));self.lease.setStaleLockTime(0)
        if not self.lease.tryLock(0): raise OSError('无法注册当前窗口')
        self.mapfile=self.directory/'members.json';self.stamp=None;self.last=None
    def describe(self,scope,path,eligible,group):
        new=[clean(scope),clean(path),bool(eligible),group if valid(group) else '']
        if new!=self.last:write(self.card,new);self.last=new
    def roster(self):
        rows={}
        for f in self.directory.glob('peer-*.json'):
            pid=f.stem[5:]
            if not valid(pid):continue
            if pid!=self.id:
                lease=C.QLockFile(str(f.with_suffix('.lock')));lease.setStaleLockTime(0)
                if lease.tryLock(0): # Removes stale lock on dead process, no expiry of busy live peers.
                    try:f.unlink(missing_ok=True)
                    except OSError:pass
                    lease.unlock();continue
            d=read(f,16384)
            if (isinstance(d,list) and len(d)==4 and all(isinstance(x,str) for x in (d[0],d[1],d[3]))
                    and type(d[2]) is bool): rows[pid]=d
        return rows
    def mapping(self):
        v=read(self.mapfile,262144)
        if not isinstance(v,dict):return {}
        return {k:g for k,g in v.items() if valid(k) and (g=='' or valid(g))}
    def changed(self):
        try:
            s=self.mapfile.stat();stamp=(s.st_ino,s.st_mtime_ns,s.st_size)
        except OSError:return None
        if stamp==self.stamp:return None
        self.stamp=stamp;return self.mapping().get(self.id)
    def choose(self,chosen,x,follow,prev):
        lock=C.QLockFile(str(self.directory/'members.lock'));lock.setStaleLockTime(5000)
        if not lock.tryLock(250):raise OSError('其他窗口正在更新同步组，请重试')
        try:
            live=self.roster();eligible={p for p,r in live.items() if r[2]}
            if self.id not in eligible:raise ValueError('当前窗口不再是可同步的单次录波')
            old=self.mapping();state={p:old.get(p,r[3]) for p,r in live.items()}
            chosen=set(chosen)&eligible;others=chosen-{self.id}
            oldgroup=state.get(self.id) or prev
            # Detaching just this window with no selection should retain remaining members' group.
            if others:
                new=uuid.uuid4().hex
                if oldgroup:
                    for p in state:
                        if state[p]==oldgroup:state[p]=''
                for p in others|{self.id}:state[p]=new
                b=RangeBus(self.token);b.path=self.directory/('x-'+new+'.json');b.publish(*x,follow=follow);b.close()
            else:state[self.id]=''
            # Unaffected groups survive. Groups reduced to one window are dissolved.
            for group in set(state.values())-{''}:
                members=[p for p in state if state[p]==group]
                if len(members)==1:state[members[0]]=''
            write(self.mapfile,state)
            return state[self.id]
        finally:lock.unlock()
    def close(self):
        try:self.card.unlink(missing_ok=True)
        except OSError:pass
        self.lease.unlock()

class Picker(W.QDialog):
    def __init__(self,parent,rows,current,selected):
        super().__init__(parent);self.setWindowTitle('选择同步时间轴的窗口');self.setMinimumWidth(390)
        box=W.QVBoxLayout(self);box.addWidget(W.QLabel('同一轮仿真的实时 / 历史 Scope（只同步 X 轴）\n只勾选当前窗口表示退出同步。'))
        self.list=W.QListWidget();box.addWidget(self.list)
        for pid,row in sorted(rows.items(),key=lambda kv:(kv[0]!=current,kv[1][0].casefold(),kv[1][1].casefold(),kv[0])):
            name,path,enabled,g=row;label=name+('（当前）' if pid==current else '')
            if len([r for r in rows.values() if r[0]==name])>1 and path:label+='  ·  '+path
            if not enabled:label+='（对比窗口不可同步）'
            i=W.QListWidgetItem(label);i.setToolTip(path);i.setData(Qt.ItemDataRole.UserRole,pid)
            flags=Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable
            if pid!=current and enabled:flags|=Qt.ItemFlag.ItemIsEnabled
            i.setFlags(flags);i.setCheckState(Qt.CheckState.Checked if pid==current or (enabled and pid in selected) else Qt.CheckState.Unchecked);self.list.addItem(i)
        buttons=W.QHBoxLayout();box.addLayout(buttons)
        for label,on in [('全选',True),('清除选择',False)]:
            b=W.QPushButton(label);buttons.addWidget(b);b.clicked.connect(lambda _,on=on:self.select_all(on))
        buttons.addStretch();ok=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel);box.addWidget(ok);ok.accepted.connect(self.accept);ok.rejected.connect(self.reject)
    def select_all(self,on):
        for n in range(self.list.count()):
            i=self.list.item(n)
            if i.flags()&Qt.ItemFlag.ItemIsEnabled:i.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
    def selection(self):
        return {self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count()) if self.list.item(i).checkState()==Qt.CheckState.Checked}

class SyncButton(W.QCheckBox):
    # Qt mouse/keyboard activation opens the chooser without changing membership on Cancel.
    def nextCheckState(self): self.window().peer_controller.choose()

class Controller:
    def __init__(self,w,owner_title,paths):
        self.w=w;self.p=None;self.at=0.;self.group='';self.bus_key=None;self.error_time=0.;self.preferred=None;self.signature=None;self.result=(None,False)
        fallback=Path(paths[0]).name if paths else 'Scope'
        if fallback=='manifest.json':fallback=Path(paths[0]).parent.name
        self.scope,self.model,self.path=map(clean,owner_title);self.scope=self.scope or fallback
        if self.w.owned or paths:
            w.setWindowTitle(self.scope+' - FastScope'+(' ['+self.model+']' if self.model else '')+(' · 完整历史录波' if w.history else ''))
    def source(self):
        w=self.w;live=w.token if w.owned and valid(w.token) else None
        files=tuple((p,w.run_ids.get(p)) for p in w.paths if p not in w.derived_paths)
        sig=(live,files)
        if sig!=self.signature:
            self.signature=sig
            identities=[recording_key(p,rid) for p,rid in files]
            if identities and identities[0][1] and all(v==identities[0] for v in identities):
                self.result=identities[0][0],True
            elif live:
                # Legacy/preview sessions without a grouped capture retain H13 semantics.
                self.result=live,len(files)<=1
            elif len(identities)==1:
                self.result=identities[0][0],bool(identities[0][0])
            else:self.result=None,False
        return self.result
    def ensure(self):
        w=self.w;tk,eligible=self.source()
        w.sync.setEnabled(bool(tk) and eligible)
        if self.p and self.p.token!=tk:self.p.close();self.p=None
        if not tk and w.sync.isChecked():self.group='';w.sync.setChecked(False)
        if tk and self.p is None:self.p=Peer(tk)
        if not w.owned and w.paths:
            first=next((p for p in w.paths if p not in w.derived_paths),None)
            if first and self.path!=first:
                self.scope=Path(first).name;self.path=first
                w.setWindowTitle(self.scope+' - FastScope'+(' · 完整历史录波' if w.history else ''))
        if self.p:self.p.describe(self.scope,self.path or self.scope,eligible,(self.group or LEGACY) if w.sync.isChecked() else '')
    def restore(self,d):
        w=self.w
        prefs=d.get('sync_peers')
        if isinstance(prefs,list) and len(prefs)<=512 and all(isinstance(x,str) and len(x)<=1024 for x in prefs):self.preferred=list(dict.fromkeys(prefs))
        live=self.p.mapping().get(self.p.id) if self.p and self.p.token==self.source()[0] else None
        if live is not None:self.setgroup(live);return
        self.group=d.get('sync_group','') if d['sync'] and valid(d.get('sync_group')) else ''
        w.sync.setChecked(d['sync'])
    def route(self):
        w=self.w
        if w.bus:w.bus.close();w.bus=None
        w.bus_last=None;w.remote_leader=False;w.sync_local=False
        tk,eligible=self.source()
        if w.sync.isChecked() and eligible and tk:
            w.bus=RangeBus(tk)
            if valid(self.group) and self.group!=LEGACY:w.bus.path=w.bus.dir/('x-'+self.group+'.json')
        self.bus_key=(tk,self.group,w.sync.isChecked(),eligible)
    def setgroup(self,g):
        if not (g=='' or valid(g)):return
        w=self.w;self.group=g;on=bool(g)
        if w.sync.isChecked()!=on:w.sync.setChecked(on)
        elif self.bus_key!=(self.source()[0],g,on,self.source()[1]):self.route()
        if self.p:self.p.describe(self.scope,self.path or self.scope,self.source()[1],g)
        w.schedule_layout()
    def tick(self):
        now=time.monotonic()
        if now<self.at:return
        self.at=now+.25
        try:
            self.ensure()
            if self.p:
                g=self.p.changed()
                if g is not None:self.setgroup(g)
                if self.bus_key!=(self.source()[0],self.group,self.w.sync.isChecked(),self.source()[1]):self.route()
        except (OSError,ValueError) as exc:
            if now>=self.error_time:self.w.statusBar().showMessage('同步窗口列表不可用：'+str(exc));self.error_time=now+10
    def choose(self):
        w=self.w
        try:
            self.ensure()
            if not self.p:return
            p=self.p;rows=p.roster();state=p.mapping()
            if p.id not in rows or not rows[p.id][2]:
                w.statusBar().showMessage('当前打开了多份对比录波，不能同步时间轴');return
            grp=state.get(p.id,rows[p.id][3])
            # Unseen compatible peers are pre-checked on the initial opening only.
            # Group state can also arrive from a different window. A confirmed
            # empty group is a choice, not an invitation to preselect everyone.
            if not grp:
                selected={i for i,r in rows.items() if r[2] and (self.preferred is None or (r[1] or r[0]) in self.preferred)}
            else:selected={i for i,r in rows.items() if grp and state.get(i,r[3])==grp}
            dialog=Picker(w,rows,p.id,selected)
            if dialog.exec()!=W.QDialog.DialogCode.Accepted:return
            if p is not self.p or p.token!=self.source()[0] or not self.source()[1]:raise ValueError('录波已切换，请重新选择')
            chosen=dialog.selection();g=p.choose(chosen,w._xlim(),w.follow.isChecked(),grp)
            self.preferred=list(dict.fromkeys(rows[i][1] or rows[i][0] for i in rows if i in chosen and i!=p.id))
            self.setgroup(g)
            if w.bus and self.group:
                # Sender is already at the seed range. Do not turn off its live follow.
                seed=w.bus.poll()
                if seed:self.w.bus_last=w._xlim()
        except (ValueError,OSError) as exc:w.statusBar().showMessage('时间同步不可用：'+str(exc))
    def close(self):
        if self.p:self.p.close();self.p=None
