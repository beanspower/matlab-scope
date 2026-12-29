import sys, unittest, tempfile
from pathlib import Path
from zipfile import ZipFile
D=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(D/'template'));import installer as ins
class Ownership(unittest.TestCase):
 def test_modified_install_never_publishes_partial_upgrade(self):
  zip_path=Path(__import__('os').environ.get('FASTSCOPE_TEST_ARCHIVES',D.parent))/'FastScope_R2016a_Lite_Hotfix15.zip'
  if not zip_path.is_file():self.skipTest('historical replay requires released H15 archive')
  src=D/'template/payload'
  with tempfile.TemporaryDirectory() as td,ZipFile(zip_path) as z:
   root=Path(td)/'v0.1.1-r2016a';m=root/'releases/R2016a/matlab';v=root/'viewer'
   for fname in z.namelist():
    rel=fname.partition('/template/payload/')[2]
    if rel.startswith(('viewer/','matlab/')):
     path=(v if rel.startswith('viewer/') else m)/rel.split('/',1)[1]
     path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(z.read(fname))
   for n in ['fastscope_capture.mexw64','FastScope.slx']:
    p=m/n;p.touch();p.with_name(n+'.fastscope-checksum').write_text(ins._sha(p))
   (m/'fastscope_capture.mexw64.passed-smoke').write_text(ins._sha(m/'fastscope_capture.mexw64'))
   menu=m/'sl_customization.m';menu.write_bytes(menu.read_bytes()+b'\n% user modified\n')
   gui=v/'fastscope/gui.py';start=ins._sha(gui)
   with self.assertRaises(RuntimeError):ins.preflight_installed_update(src,root,root/'logs'/'untouched')
   self.assertEqual(start,ins._sha(gui));self.assertFalse(list(root.rglob('*.bak')));self.assertTrue(menu.read_bytes().endswith(b'% user modified\n'))
if __name__=='__main__':unittest.main()
