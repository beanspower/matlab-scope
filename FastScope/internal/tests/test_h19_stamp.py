import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template'));import installer as I
class Stamp(unittest.TestCase):
 def test_invalid_identity_and_links(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);b=p/'fastscope_capture.mexw64';b.write_bytes(b'original');sha=I._sha(b)
   for s in ['.fastscope-checksum','.passed-smoke']:b.with_name(b.name+s).write_text(sha)
   marker=b.with_name(b.name+'.source-abi')
   files=[p/f for f in ('fastscope_capture.c','fs_record.h','fs_fxp.h','fastscope_compile_2016a.m')]
   for f in files:f.write_text(f.name)
   text='FSABI1:'+':'.join([sha]+[I._sha(f) for f in files]);marker.write_text(text)
   self.assertIsNone(I._generated_preflight(p,None,p))
   for msg in [text[:-4],text.replace(sha,'1'*64),text[:-64]+'f'*64]:
    marker.write_text(msg)
    with self.assertRaises(RuntimeError):I._generated_preflight(p,None,p)
    self.assertEqual(b.read_bytes(),b'original')
