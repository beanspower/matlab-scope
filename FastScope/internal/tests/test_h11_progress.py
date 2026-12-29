import json, tempfile, unittest, sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
from fastscope.data import Run
class RealProgress(unittest.TestCase):
    def test_cold_warm_append_and_exact_work(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td); n=400000; cols=2; g=d/'data.bin'
            (d/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':g.name,'names':['i','v']}]}))
            def append(offset,n):
                tt=np.arange(offset,offset+n,dtype='<f8')
                with g.open('ab') as f:np.column_stack((tt,tt%16,-tt)).tofile(f)
            def size(n):
                width=cols; rawstride=(cols+1)*8; level=128; total=(n//level)*level*rawstride
                while level*8<=n:
                    level*=8;total+=(n//level)*8*width*6*8
                return total
            append(0,n)
            with Run(d) as run:
                events=[];cb=lambda a,b:events.append((a,b))
                x,y=run.read('i',0,n,160,progress=cb)
                self.assertEqual((min(y),max(y)),(0,15))
                def check(expect):
                    self.assertGreater(len(events),2)
                    self.assertEqual(events[0],(0,expect));self.assertEqual(events[-1],(expect,expect))
                    self.assertTrue(all(b==expect for a,b in events));self.assertEqual([a for a,b in events],sorted(set(a for a,b in events)))
                check(size(n));events.clear()
                run.read('v',0,n,160,progress=cb);self.assertFalse(events)
                append(n,10000);run.refresh();run.read('v',0,n+10000,160,progress=cb)
                check(size(n+10000)-size(n))
if __name__=='__main__':unittest.main()
