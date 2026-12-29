"""Raw-run user-facing calculator acceptance; no display samples or model mutation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json,math,sys,unittest
import numpy as np
HOME=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HOME/'template/payload/viewer'))
from fastscope.calculator import calculate
from fastscope.data import Run

class TestCalculator(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);base=Path(tmp.name)
        r=base/'source';r.mkdir();self.dest=base/'derived';self.dest.mkdir()
        groups=[]
        for idx,(name,t,y) in enumerate((('V',[0,.5,2],[0,1,4]),('I',[0,1,2],[0,2,4]),('gate',[0,1,1,2],[0,0,1,1]),('pwm',list(range(7)),[0,1,0,1,0,1,0]))):
            f='g%d.bin'%idx;np.column_stack((t,y)).astype('<f8').tofile(r/f);groups.append(dict(file=f,names=[name]))
        (r/'manifest.json').write_text(json.dumps(dict(version=1,groups=groups)))
        self.orig={p:p.read_bytes() for p in r.iterdir()}
        self.run=Run(r);self.addCleanup(self.run.close)
        self.sig=dict(S1='V',S2='I',S3='gate',S4='pwm')
    def calc(self,expr,**kw):
        return calculate(self.run,expr,self.sig,0,6,'Z',output_dir=self.dest,**kw)
    def check(self,d,t,y):
        with Run(d) as r:
            self.assertEqual(r.channels,['Z']);a,b=r.raw('Z',-1,10);np.testing.assert_allclose(t,a);np.testing.assert_allclose(y,b)
            self.assertEqual(r.stats('Z',0,10)['max'],np.max(y))
        for p,v in self.orig.items():self.assertEqual(p.read_bytes(),v)
    def test_linear_reference_and_derived_roundtrip(self):
        d=self.calc('S1*S2 + avg(S1)')
        self.assertEqual(d.parent,self.dest)
        self.check(d,[0,.5,2],[2,3,18])
    def test_hold_and_duplicate_time(self):
        self.check(self.calc('S1+S3',alignment='zoh'),[0,.5,2],[0,1,5])
        with self.assertRaisesRegex(ValueError,'Repeated'):self.calc('S1+S3')
        self.check(self.calc('S3+S3'),[0,1,1,2],[0,0,2,2])
    def test_scalars_timeweighted(self):
        for expr,v in [('rms(S1)',4/math.sqrt(3)),('avg(S1)',2),('integral(S1)',4),('max(S1)-min(S1)',4),('freq(S4)',.5),('sqrt(abs(-9))^2',9)]:
            self.assertAlmostEqual(self.calc(expr),v)
        self.assertAlmostEqual(self.calc('integral(S1)',alignment='zoh'),1.5)
        self.assertFalse(list(self.dest.iterdir()))
    def test_cross_run_and_no_overlap(self):
        d=self.calc('S1+1')
        with Run(d) as second:
            dv=calculate(None,'min(S1,S2)',{'S1':(self.run,'V'),'S2':(second,'Z')},0,2,'Z',output_dir=self.dest)
            self.check(dv,[0,.5,2],[0,1,4])
            with self.assertRaisesRegex(ValueError,'No recorded'):calculate(second,'S1',{'S1':'Z'},3,4)
    def test_refusal_and_bounds(self):
        for bad in ["__import__('os')",'S1.__class__','S1[0]','S1**(2+2)','2**1000','S9','S1; S2','sum(S1)','True','avg(1)','1/0','sqrt(-1)','S1**S2','x=2','0'*513]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.calc(bad)
        with self.assertRaisesRegex(ValueError,'limit'):self.calc('S1+S2',max_samples=2)
        with self.assertRaises(ValueError):self.calc('S1',alignment='other')
        self.assertFalse(list(self.dest.iterdir()))
if __name__=='__main__':unittest.main()
