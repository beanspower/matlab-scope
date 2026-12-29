"""Actual routing/deployment with temp roots and mocked platform-specific execution."""
import hashlib,unittest,sys,shutil,tempfile
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parents[1];sys.path.insert(0,str(D/'template'))
import installer as ins, setup23 as app
class Setup(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory(prefix='示波器 工具 ');self.addCleanup(t.cleanup);self.a=Path(t.name)
  self.src=self.a/'media with spaces'/ 'template';self.p=self.src/'payload';self.base=self.a/'本地目录';self.r=self.base/'FastScope/v0.1.1-r2016a'
  self.v=self.r/'viewer';self.m=self.r/'releases/R2016a/matlab'
  for k in ('viewer/app.py','matlab/capture.m','viewer/runtime/python.exe','toolchain/tdm64/bin/gcc.exe'):
   f=self.p/k;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(k.encode())
  self.stock={k.relative_to(self.p).as_posix().removeprefix('toolchain/'):ins._sha(k) for k in self.p.rglob('*') if k.is_file()}
  self.called=[]
  def simulate(rel,exe,root,p,log,**kw):
   self.assertTrue(kw['unattended']);self.called.append(rel);ins.deploy(p/'matlab',self.m,current_log=log);return 'OK SIMULATED'
  for patcher in (patch.object(app,'inventory',return_value=self.stock),patch.object(ins,'HERE',self.src),patch.object(ins,'select_auto',return_value=[('R2016a','mock')]),patch.object(ins,'discover',return_value=[]),patch.object(ins,'bundled_compiler',return_value=('toolchain','OK')),patch.object(ins,'runtime_check',return_value=None),patch.object(ins,'setup_release',simulate),patch.object(ins,'_H15_NEW_VIEWER',{}),patch.object(ins,'_H15_NEW_MATLAB',{}),patch.object(ins,'_H20_EXTRA',{}),patch.object(ins,'_H20_ADDED',{}),patch.object(ins,'_H19_EXTRA',{}),patch.object(ins,'_H19_ADDED',{}),patch.object(ins,'_H19_REQUIRED',{})):
   patcher.start();self.addCleanup(patcher.stop)
 def test_fresh_then_lite_idempotent_and_missing_stock(self):
  self.assertEqual(app.run(ins,self.base,full=True),0)
  shutil.rmtree(self.p/'viewer/runtime');shutil.rmtree(self.p/'toolchain')
  self.assertEqual(app.run(ins,self.base),0)
  (self.v/'app.py').unlink();(self.m/'capture.m').unlink()
  self.assertEqual(app.run(ins,self.base),0)
  self.assertEqual((self.m/'capture.m').read_bytes(),b'matlab/capture.m');self.assertEqual(len(self.called),3)
 def test_partial_requires_verified_dependencies(self):
  self.assertEqual(app.run(ins,self.base),78)
  self.assertEqual(app.run(ins,self.base,full=True),0)
  (self.v/'runtime/python.exe').unlink()
  self.assertEqual(app.run(ins,self.base),78)
  self.assertEqual(app.run(ins,self.base,full=True),0)
  self.assertTrue((self.v/'runtime/python.exe').is_file())
 def test_modified_and_unowned_never_overwritten(self):
  self.assertEqual(app.run(ins,self.base,full=True),0)
  (self.v/'app.py').unlink();f=self.m/'capture.m';f.write_text('custom')
  with self.assertRaises(RuntimeError):app.run(ins,self.base,full=True)
  self.assertEqual(f.read_text(),'custom');self.assertFalse((self.v/'app.py').exists())
  f.write_bytes(b'matlab/capture.m');(self.m/'FastScope.slx').write_bytes(b'private')
  with self.assertRaises(RuntimeError):app.run(ins,self.base,full=True)
  self.assertFalse((self.v/'app.py').exists())
 def test_media_and_installed_vendor_tampering_fail(self):
  self.assertEqual(app.run(ins,self.base,full=True),0)
  (self.v/'runtime/python.exe').write_text('changed')
  with self.assertRaises(RuntimeError):app.run(ins,self.base)
  (self.p/'viewer/runtime/python.exe').write_text('bad')
  with self.assertRaises(RuntimeError):app.run(ins,self.base,full=True)
