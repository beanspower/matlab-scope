import unittest,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
from fastscope.analysis import spectrum
class FFT(unittest.TestCase):
 def test_tones_dc_and_nyquist(self):
  n=8192;t=np.arange(n)/8192;y=2.5+3*np.cos(2*np.pi*1000*t)+.7*(-1.)**np.arange(n)
  for w in ('hann','hamming','blackman','rectangular'):
   for rm in (True,False):
    f,a,ip=spectrum(t,y,window=w,remove_dc=rm);self.assertFalse(ip)
    self.assertAlmostEqual(f[1000],1000);self.assertAlmostEqual(a[1000],3,places=9)
    self.assertAlmostEqual(a[0],0 if rm else 2.5,places=9);self.assertAlmostEqual(a[-1],.7,places=9)
 def test_odd(self):
  n=1001;t=np.arange(n)/n;y=4*np.cos(2*np.pi*500*t)
  self.assertAlmostEqual(spectrum(t,y,window='rectangular')[1][-1],4,places=9)
 def test_jitter(self):
  n=12000;k=np.arange(n);t=(k+.02*np.sin(.25*k))/12000;y=np.sin(2*np.pi*1000*t)
  f,a,ip=spectrum(t,y);self.assertTrue(ip);self.assertLess(abs(f[a.argmax()]-1000),.1);self.assertLess(abs(max(a)-1),.02)
 def test_invalid(self):
  for x,y in (([0,1,1,2],[1]*4),([0,1,2,3],[0,1,np.nan,2]),([0,1,2],[1]*3),([0,1,3,2],[1]*4)):
   with self.assertRaises(ValueError):spectrum(x,y)
  with self.assertRaises(ValueError):spectrum(range(20),[1]*20,max_samples=19)
  with self.assertRaises(ValueError):spectrum(range(6),range(6),window='custom')
if __name__=='__main__':unittest.main()
