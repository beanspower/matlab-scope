import sys,pathlib,tempfile,unittest
import numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"viewer"))
from fastscope.analysis import estimate_frequency,spectrum,calculate,write_csv
class Analysis(unittest.TestCase):
    def test_frequency_spectrum(self):
        t=np.arange(10000)/1e6
        y=2*np.sin(2*np.pi*10000*t)
        d=estimate_frequency(t,y)
        self.assertAlmostEqual(d['frequency_hz'],10000,places=6)
        freq,amp,rs=spectrum(t,y)
        i=int(np.argmax(amp))
        self.assertFalse(rs)
        self.assertAlmostEqual(freq[i],10000,places=4)
        self.assertAlmostEqual(amp[i],2,places=4)
        t=t+1e-8*np.sin(np.arange(len(t)))
        self.assertTrue(spectrum(t,2*np.sin(2*np.pi*10000*t))[2])
    def test_calculate_export(self):
        t=np.array([0.,1.,2.]); a=np.array([2.,4.,6.]);b=np.array([1.,0.,3.])
        _,v,resample=calculate(t,a,t,b,'/')
        self.assertFalse(resample);self.assertTrue(np.isnan(v[1]))
        tt,v,resample=calculate(t,a,[.5,1.5,2.5],[1,2,3],'*')
        self.assertTrue(resample);np.testing.assert_allclose(tt,[1,2]);np.testing.assert_allclose(v,[6,15])
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'trace.csv'
            self.assertEqual(write_csv(path,[(t,a)],'a'),3)
            self.assertIn('time_s,a',path.read_text(encoding='utf-8-sig'))
if __name__=='__main__':unittest.main()
