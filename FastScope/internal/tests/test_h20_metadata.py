"""New group metadata must not change original capture identity/data on archive."""
import sys,tempfile,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
import numpy as np
from fastscope.archive import save_record
from fastscope.data import Run
class Metadata(unittest.TestCase):
 def test_archive_shape_precision_and_components(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'raw';p.mkdir();q=p.parent/'archived'
   names=[f'v[{i}].{part}' for i in range(1,5) for part in ('Re','Im')]
   mf={'version':1,'groups':[{'file':'g.bin','names':names,'displayNames':names,'shape':[2,2],'complex':True,'dtype':'double'},{'file':'h.bin','names':['count'],'precision':'binary64-rounded','dtype':'fixed-point'}]}
   text=json.dumps(mf,ensure_ascii=False).encode();(p/'manifest.json').write_bytes(text);(p/'done').touch()
   v=np.arange(45.,dtype='<f8').reshape(5,9);v[:,0]=np.arange(5.);v.tofile(p/'g.bin');w=np.column_stack([np.arange(5.),np.arange(5.)+2.**53]).astype('<f8');w.tofile(p/'h.bin')
   dest=save_record(p,q);self.assertEqual((dest/'manifest.json').read_bytes(),text);self.assertEqual((dest/'g.bin').read_bytes(),v.tobytes());self.assertEqual((dest/'h.bin').read_bytes(),w.tobytes())
   with Run(dest) as r:self.assertEqual(r.channels,names+['count']);np.testing.assert_array_equal(r.raw(names[3],0,4),[v[:,0],v[:,4]])
if __name__=='__main__':unittest.main()
