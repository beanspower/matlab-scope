"""Session-local X-range only. Tokens originate from the owned MATLAB pipe, never a manifest."""
import json,math,os,re,stat,tempfile,uuid
from pathlib import Path

class RangeBus:
    def __init__(self,token):
        if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{32}',token):raise ValueError('Invalid simulation token')
        self.closed=False;self.seen=None;self.id=uuid.uuid4().hex
        self.dir=Path(tempfile.gettempdir())/('FastScopeX-'+token)
        self.dir.mkdir(mode=0o700,exist_ok=True)
        s=self.dir.lstat()
        if not stat.S_ISDIR(s.st_mode) or getattr(s,'st_file_attributes',0)&1024 or (os.name=='posix' and (s.st_uid!=os.getuid() or s.st_mode&0o077)):raise ValueError('Unsafe sync directory')
        self.path=self.dir/'x.json'
    @staticmethod
    def valid(lo,hi):
        return (type(lo) in (float,int) and type(hi) in (float,int) and math.isfinite(lo)
                and math.isfinite(hi) and hi>lo and math.isfinite(hi-lo))
    def publish(self,lo,hi,follow=False):
        if self.closed or not self.valid(lo,hi):return
        eid=uuid.uuid4().hex;tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='ascii',dir=self.dir,prefix='.x-',delete=False) as f:
                tmp=Path(f.name);json.dump([eid,self.id,float(lo),float(hi),bool(follow)],f)
            os.replace(tmp,self.path);self.seen=eid
        except OSError:pass
        finally:
            if tmp:
                try:tmp.unlink(missing_ok=True)
                except OSError:pass
    def poll(self):
        if self.closed:return None
        try:
            st=self.path.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size>1024 or getattr(st,'st_file_attributes',0)&1024:return None
            with self.path.open('rb') as f:v=json.loads(f.read(1025))
            if not isinstance(v,list) or len(v)!=5:return None
            eid,sender,lo,hi,follow=v
            if not all(isinstance(x,str) and re.fullmatch('[0-9a-f]{32}',x) for x in [eid,sender]) or type(follow) is not bool or not self.valid(lo,hi) or eid==self.seen:return None
            self.seen=eid
            if sender!=self.id:return float(lo),float(hi),follow
        except (OSError,ValueError,TypeError,OverflowError):pass
        return None
    def close(self):
        self.closed=True
