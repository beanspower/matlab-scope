import json, sys, tempfile, struct, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
from fastscope.data import Run
from fastscope.archive import save_record
class Metadata(unittest.TestCase):
 def test_raw_and_archives_remain_exact_across_optional_fields(self):
  with tempfile.TemporaryDirectory() as dt:
   root=Path(dt);src=root/'raw';src.mkdir()
   for with_meta in [False,True]:
    groups=[dict(file='g.bin',names=['rawSource/P1']),dict(file='h.bin',names=['rawUnconnected'])]
    if with_meta:groups[0].update(connected=True,displayNames=['开关波形']);groups[1].update(connected=False)
    manifest=json.dumps(dict(version=1,groups=groups),ensure_ascii=False).encode()
    (src/'manifest.json').write_bytes(manifest);(src/'done').touch()
    binary=struct.pack('<dddd',0.,2.,1.,4.);(src/'g.bin').write_bytes(binary);(src/'h.bin').write_bytes(binary)
    with Run(src,snapshot=True) as r:
     self.assertEqual(r.channels,['rawSource/P1','rawUnconnected'])
     self.assertEqual(r.nearest('rawSource/P1',1.),(1.,4.));self.assertEqual(r.stats('rawUnconnected',0,1)['max'],4)
    copy=save_record(src,root/('h16' if with_meta else 'legacy'))
    self.assertEqual((copy/'manifest.json').read_bytes(),manifest)
    for n in ('g.bin','h.bin'):self.assertEqual((copy/n).read_bytes(),binary)
if __name__=='__main__':unittest.main()
