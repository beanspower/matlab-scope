"""Completed-only, exact-byte portable archive tests; no Windows/MATLAB claim."""
import os,sys,json,tempfile,struct,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'template/payload/viewer'))
from fastscope.archive import save_record
def refuse(action,exc=(OSError,ValueError)):
 try:action()
 except exc:return
 raise AssertionError('bad input accepted')
with tempfile.TemporaryDirectory(prefix='fs-copy-') as t:
 base=Path(t);src=base/'原始 数据';src.mkdir();dest=base/'备份 A'
 group=src/'group0.bin';mf=src/'manifest.json';done=src/'done'
 def manifest(name='group0.bin'):
  mf.write_text(json.dumps({'version':1,'groups':[{'file':name,'names':['电压','PWM']}]}),encoding='UTF-8')
 manifest();group.write_bytes(struct.pack('<3d',.02,300,1)*200000)
 for n in ['layout.current.json','layout.initial.json']:(src/n).write_text('{"format":"FastScopeLayout1","mode":2}')
 (src/'fastscope.layout.json').write_text(json.dumps({'format':'FastScopeLayout1','records':[{'V':[True,'g','v']}]}))
 (src/'fastscope.view.json').write_text(json.dumps(dict(format='FastScopeRunView1',x=[1,2],follow=False,unit='µs')))
 for n in ['viewer.log','layout.enabled','old.idx']:(src/n).write_text('do not copy')
 refuse(lambda:save_record(src,dest));assert not dest.exists()
 done.touch();cb=[];assert save_record(src,dest,lambda a,b:cb.append((a,b)))==dest
 expected={'manifest.json','group0.bin','layout.current.json','layout.initial.json','done','fastscope.view.json','fastscope.layout.json'};assert {p.name for p in dest.iterdir()}==expected
 assert all((dest/n).read_bytes()==(src/n).read_bytes() for n in expected)
 assert cb[-1][0]==cb[-1][1] and cb[0][0]==0
 refuse(lambda:save_record(src,dest),FileExistsError);refuse(lambda:save_record(src,src/'nested'))
 for bad in ['../bad.bin','a/b.bin','../scope','../g.bin','a:b.bin','CON.bin','/tmp/g.bin']:
  manifest(bad);refuse(lambda:save_record(src,base/'bad'));assert not (base/'bad').exists()
 manifest()
 with group.open('ab') as f:f.write(b'X')
 refuse(lambda:save_record(src,base/'bad'));group.write_bytes((dest/'group0.bin').read_bytes())
 sy=base/'link';sy.symlink_to(src,target_is_directory=True);refuse(lambda:save_record(sy,base/'bad'))
 mf.rename(src/'real');mf.symlink_to(src/'real');refuse(lambda:save_record(src,base/'bad'));mf.unlink();(src/'real').rename(mf)
 # A destination racing into existence just before publication is not overwritten.
 target=base/'concurrent';save=lambda a,b:target.mkdir(exist_ok=True) if a==b and a else None
 refuse(lambda:save_record(src,target,save),FileExistsError);assert target.is_dir() and not list(target.iterdir())
 def cancel(a,b):
  if a>=4000000:raise RuntimeError('cancel')
 refuse(lambda:save_record(src,base/'cancel',cancel),RuntimeError)
 assert not (base/'cancel').exists() and not list(base.glob('.fastscope-export-*'))
 print('PASS: real UTF-8 paths, 4.8MB raw byte equality and portable layouts, live/partial group refused, path escape/link/reserved names refused, publish-race/no overwrite, cancel cleanup.')
