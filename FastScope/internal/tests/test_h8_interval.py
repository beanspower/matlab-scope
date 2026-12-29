import math,unittest,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'template/payload/viewer'))
from fastscope.interval import measure

class Raw:
    def __init__(self,t,v,chunk=2):self.t=np.array(t,dtype=float);self.v=np.array(v,dtype=float);self.chunk=chunk
    def iter_raw(self,ch,a,b):
        mask=(self.t>=a)&(self.t<=b);t=self.t[mask];v=self.v[mask]
        for i in range(0,len(t),self.chunk):yield t[i:i+self.chunk],v[i:i+self.chunk]

class Measurements(unittest.TestCase):
    def m(self,t,v,**kw):return measure(Raw(t,v),'x',-100,100,**kw)
    def test_pwm(self):
        d=self.m(range(13),[0,1,1,0,0,1,1,0,0,1,1,0,0]);self.assertEqual(d['mode'],'zoh')
        for key,x in dict(min=0,max=1,cycles=2,period_s=4,frequency_hz=.25,ton_s=2,toff_s=2,duty_pos=50,duty_neg=50,integral=6,rms=math.sqrt(.5)).items():self.assertAlmostEqual(d[key],x)
    def test_analog_crossing(self):
        d=self.m([0,2,4,6,8],[0,4,0,4,0],threshold=1)
        self.assertEqual(d['mode'],'linear')
        for k,x in dict(period_s=4,ton_s=3,toff_s=1,duty_pos=75,mean=2,rms=4/math.sqrt(3)).items():self.assertAlmostEqual(d[k],x)
    def test_gaps_do_not_join_periods(self):
        d=self.m(range(8),[0,1,0,np.nan,0,1,0,np.inf])
        self.assertIsNone(d['frequency_hz']);self.assertEqual(d['count'],6);self.assertEqual(d['valid_duration_s'],4)
    def test_flat_single_sided(self):
        for y in ([0]*8,[3]*8,[np.nan]*8,[0,0,1,1]):
            d=self.m(range(len(y)),y)
            self.assertEqual(d['cycles'],0);self.assertIsNone(d['period_s']);self.assertIsNone(d['duty_pos'])
        d=self.m([3,3],[0,1]);self.assertIsNone(d['mean'])
    def test_changing_period_weights_and_chunk_boundaries(self):
        t=[0,1,2,4,6,10];v=[0,1,0,1,0,1]
        for chunk in (1,2,3,500):
            d=measure(Raw(t,v,chunk),'ch',0,10)
            self.assertAlmostEqual(d['period_s'],4.5);self.assertAlmostEqual(d['ton_s'],1.5)
            self.assertAlmostEqual(d['duty_pos'],100/3);self.assertEqual(d['cycles'],2)
    def test_limits(self):
        with self.assertRaises(ValueError):self.m([1],[0],threshold=np.nan)
        with self.assertRaises(ValueError):self.m([1],[0],mode='invalid')
