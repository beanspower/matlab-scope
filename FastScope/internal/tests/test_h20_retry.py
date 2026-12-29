"""Exact released H19 MEX acceptance and a failed H20 upgrade retry."""
import sys,tempfile,unittest
from zipfile import ZipFile
from pathlib import Path
HERE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(HERE/'template'));import installer as I
class Retry(unittest.TestCase):
 def test_old_migration_and_retry(self):
  path=Path(__import__('os').environ.get('FASTSCOPE_TEST_ARCHIVES',HERE.parent))/'FastScope_R2016a_Lite_Hotfix19.zip'
  if not path.is_file():self.skipTest('historical fixture missing')
  with tempfile.TemporaryDirectory() as td,ZipFile(path) as z:
   m=Path(td)/'v0.1.1-r2016a/releases/R2016a/matlab';m.mkdir(parents=True);src=HERE/'template/payload/matlab'
   for name in z.namelist():
    rel=name.partition('/template/payload/matlab/')[2]
    if rel:
     f=m/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(z.read(name))
   mx=m/'fastscope_capture.mexw64';mx.write_bytes(b'H19 MEX, verified');sha=I._sha(mx)
   for s in ['.fastscope-checksum','.passed-smoke']:mx.with_name(mx.name+s).write_text(sha)
   abi=mx.with_name(mx.name+'.source-abi');parts=['fastscope_capture.c','fs_record.h','fs_fxp.h','fastscope_compile_2016a.m']
   marker='FSABI1:'+':'.join([sha]+[I._sha(m/p) for p in parts]);abi.write_text(marker)
   I.deploy(src,m,preflight_only=True);I.deploy(src,m);assert abi.read_text()==marker
   I.deploy(src,m,preflight_only=True);I.deploy(src,m);self.assertEqual(mx.read_bytes(),b'H19 MEX, verified')
   c=m/'fastscope_capture.c';old=c.with_name(c.name+'.before-h20.bak')
   if old.is_file():
    old.write_bytes(b'user-modified')
    with self.assertRaises(RuntimeError):I.deploy(src,m,preflight_only=True)
   self.assertEqual(abi.read_text(),marker)
if __name__=='__main__':unittest.main()
