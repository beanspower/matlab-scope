"""H25 raw calculator: multi-pass accuracy, exact crossing median, freeze and resource tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import errno,json,sys,unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
from fastscope import h22_calculation as E
from fastscope.data import Run,_Group
from fastscope.analysis import estimate_frequency
from fastscope.calculator import calculate


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name); self.out=self.base/'derived';self.out.mkdir()
    def source(self, name,t,*cols):
        root=self.base/name;root.mkdir()
        np.column_stack((t,)+cols).astype('<f8').tofile(root/'g.bin')
        names=['ch%d'%i for i in range(len(cols))]
        (root/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'file':'g.bin','names':names}]}))
        r=Run(root,snapshot=True);self.addCleanup(r.close)
        return [(r,n) for n in names]
    def ev(self,expr,src,mode='linear',**kw):
        return E.calculate_snapshot(expr,{f'S{i+1}':c for i,c in enumerate(src)},None,None,'out',mode,self.out,**kw)
    def test_large_every_reducer_nested_and_exact_median(self):
        n=1_000_013
        t=np.arange(n,dtype=float)*.125
        gate=(np.arange(n)%4>=2).astype(float); ramp=t+37.
        src=self.source('large',t,ramp,gate)
        real=_Group.rows;maxread=[0]
        def read(group,fh,a,b):
            maxread[0]=max(maxread[0],b-a);return real(group,fh,a,b)
        events=[]
        with patch.object(_Group,'rows',read):
            for expr,expected in [
                ('min(S1)',37.),('max(S1)',t[-1]+37),
                ('avg(S1)',37+t[-1]*.5),('integral(S1)',(37+t[-1]*.5)*t[-1]),
                ('rms(S1)',np.sqrt(37**2+37*t[-1]+t[-1]**2/3)),
                ('freq(S2)',2.),('frequency(S2)',2.),
                ('avg(S1*S2)',np.sum(np.diff(t)*.5*((ramp*gate)[:-1]+(ramp*gate)[1:]))/t[-1]),
                ('avg(S1-max(S2))',36+t[-1]*.5)]:
                with self.subTest(expr=expr):
                    v=self.ev(expr,src,progress=lambda n,total,p:events.append((n,total,p)))
                    np.testing.assert_allclose(v,expected,rtol=1e-12)
            self.assertEqual(self.ev('freq(S2)',src,'zoh'),2)
            smooth=self.ev('S1-avg(S1)',src)
            with Run(smooth,snapshot=True) as r:
                self.assertEqual(r.snapshot_counts(),(n,))
                for x,y in r.iter_raw('out',t[0],t[-1]):
                    np.testing.assert_allclose(y,x-.5*t[-1],atol=1e-9)
        self.assertLessEqual(maxread[0],E._CHUNK)
        self.assertTrue(any('8/8' in p for _,_,p in events))
        self.assertTrue(all(0<=n<=total for n,total,_ in events))
        self.assertEqual(set(self.out.iterdir()),{smooth})
    def test_different_clock_large_jump_duplicate_times_zero_order(self):
        t=np.array([0.,.18,1.,1.,2.,3.,5.,7.,8.,10.])
        a=2+t
        s=np.linspace(.1,9.5,329);v=(s**2-.7)
        src=self.source('ref',t,a)+self.source('fine',s,v)
        u=t[(t>=s[0])&(t<=s[-1])]
        with patch.object(E,'_CHUNK',3):
            for mode in ['linear','zoh']:
                z=np.interp(u,s,v) if mode=='linear' else v[s.searchsorted(u,'right')-1]
                prod=z*(2+u);dt=np.diff(u)
                m=np.sum(dt*(.5*(prod[1:]+prod[:-1]) if mode=='linear' else prod[:-1]))/(u[-1]-u[0])
                self.assertAlmostEqual(self.ev('avg(S1*S2)',src,mode),m)
                d=self.ev('S1*S2-avg(S1*S2)',src,mode)
                with Run(d) as r:
                    x,y=r.raw('out',-1,10);np.testing.assert_array_equal(x,u);np.testing.assert_allclose(y,prod-m)
            ss=np.r_[np.ones(11),[2.,3.,5.]]
            dup=self.source('duplicate',ss,np.arange(len(ss)))
            src=self.source('small',np.array([1.,1.5,2.,4.]),np.zeros(4))+dup
            d=self.ev('S1+S2',src,'zoh')
            with Run(d) as r:
                np.testing.assert_equal(r.raw('out',0.,5.)[1],[10.,10.,11.,12.])
            with self.assertRaisesRegex(ValueError,'Repeated'):
                self.ev('avg(S1*S2)',src)
    def test_crossing_median_even_odd_linear_hold_seams(self):
        rng=np.random.default_rng(39)
        for idx,n in enumerate((249,252)):
            t=np.cumsum(rng.uniform(.2,1.,size=n))
            y=np.resize([-.8,.1,.9,-1.3],n)+.05*np.sin(t)
            src=self.source('freq'+str(idx),t,y);mid=(y.max()+y.min())/2
            z=t[1:][(y[:-1]<mid)&(y[1:]>=mid)]
            with patch.object(E,'_CHUNK',4):
                self.assertEqual(self.ev('freq(S1)',src),estimate_frequency(t,y)['frequency_hz'])
                self.assertEqual(self.ev('freq(S1)',src,'zoh'),1/np.median(np.diff(z)))
        s=self.source('ambiguous',[0.,1.,1.,1.,2.],[0.,1.,0.,1.,0.])
        with self.assertRaisesRegex(ValueError,'distinct'):
            self.ev('freq(S1)',s,'zoh')
    def test_nonfinite_domain_empty_and_scalar(self):
        sig=self.source('bad',[0.,1.,2.,3.],[1.,0.,2.,np.nan])
        for expr in ('avg(S1)','min(S1)','max(S1)','rms(S1)','integral(S1)','freq(S1)','max(1/S1)'):
            with self.subTest(expr=expr),self.assertRaisesRegex(ValueError,'finite'):
                self.ev(expr,sig)
        with self.assertRaisesRegex(ValueError,'waveform'):
            self.ev('avg(max(S1))',sig)
        self.assertEqual(self.ev('sqrt(16)',[]),4)
        out=self.ev('1/S1',sig)
        with Run(out) as r:
            np.testing.assert_array_equal(r.raw('out',0,3)[1],[1.,np.nan,.5,np.nan])
        with self.assertRaisesRegex(ValueError,'No common'):
            a=self.source('gap',[0.,10.],[1.,2.]);b=self.source('inGap',[1.,2.],[1.,2.]);self.ev('S1+S2',a+b)
    def test_freeze_growth_cancellation_and_resource_cleanup(self):
        t=np.arange(224.);src=self.source('cancel',t,.5*t+2,(t%2).astype(float))
        gpath=src[0][0].path/'g.bin'
        with gpath.open('ab') as f:
            np.array([[224.,9e12,0.]],'<f8').tofile(f)
        self.assertAlmostEqual(self.ev('avg(S1)',src),.25*223+2.)
        for expr,stage in [('S1-avg(S1)','统计'),('S1-avg(S1)','生成'),('freq(S2)','提取'),('freq(S2)','中位数')]:
            stopped=[False]
            def progress(n,total,p):
                if stage in p and n>0:stopped[0]=True
            with patch.object(E,'_CHUNK',5),self.assertRaises(E.CalculationCancelled):
                self.ev(expr,src,progress=progress,cancel=lambda:stopped[0])
            self.assertFalse(list(self.out.iterdir()))
        for patcher in (patch.object(E,'_available',return_value=32768),patch.object(_Group,'rows',side_effect=MemoryError)):
            with patcher,self.assertRaisesRegex(E.CalculationResourceError,'内存不足.*当前视窗.*游标'):
                self.ev('S1-avg(S1)',src)
        with patch.object(E,'_write',side_effect=OSError(errno.ENOSPC,'out')),self.assertRaisesRegex(E.CalculationResourceError,'磁盘.*当前视窗'):
            self.ev('S1+1',src)
        self.assertFalse(list(self.out.iterdir()))
        self.assertEqual(gpath.stat().st_size,225*24)
    def test_low_memory_adaptive_blocks_and_public_optin_cap(self):
        t=np.arange(17003.);src=self.source('adaptive',t,np.sin(t))
        sizes=[];real=_Group.rows
        def track(g,f,i,j):
            sizes.append(j-i);return real(g,f,i,j)
        with patch.object(E,'_available',return_value=1_200_000),patch.object(_Group,'rows',track):
            v=self.ev('avg(S1)',src)
        self.assertAlmostEqual(v,np.sum((np.sin(t[:-1])+np.sin(t[1:]))*.5)/(t[-1]-t[0]))
        self.assertLess(max(sizes),1000)
        r,name=src[0]
        with self.assertRaisesRegex(ValueError,'caller-selected limit'):
            calculate(r,'avg(S1)',{'S1':name},0,t[-1],max_samples=100)
        self.assertAlmostEqual(calculate(r,'avg(S1)',{'S1':name},0,t[-1]),v)


if __name__=='__main__':unittest.main()
