"""Core regression tests. Optional benchmark: python tests/test_data.py --bench."""
from pathlib import Path
import os,sys,unittest,tempfile,json,time
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"viewer"))
from fastscope.data import Run


class Logs(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.p = Path(self.d.name)
    def runfile(self,groups):
        (self.p/"manifest.json").write_text(json.dumps(dict(version=1,groups=groups)),encoding="utf-8")
        r = Run(self.p)
        self.addCleanup(r.close)
        return r
    def test_partial_append_duplicate_and_multi_rate(self):
        r = self.runfile([dict(file="a",names=["V","V"]),dict(file="b",names=["I"])])
        self.assertEqual(r.channels,["V","V [2]","I"])
        self.assertIsNone(r.bounds())
        d=np.array([[0,1,3],[.1,2,4],[.1,7,8],[.6,4,5]],dtype="<f8").tobytes()
        (self.p/"a").write_bytes(d[:2*24+7])
        self.assertTrue(r.refresh())
        self.assertEqual(r.bounds(),(0,.1))
        with (self.p/"a").open("ab") as f: f.write(d[2*24+7:2*24+13])
        self.assertFalse(r.refresh())
        with (self.p/"a").open("ab") as f: f.write(d[2*24+13:])
        np.array([[-1,4],[1,10]],dtype="<f8").tofile(self.p/"b")
        self.assertTrue(r.refresh())
        self.assertEqual(r.bounds(),(-1,1))
        np.testing.assert_array_equal(r.read("V [2]",.1,.1)[1],[4,8])
        self.assertEqual(r.nearest("V",.1),(.1,2))
        self.assertEqual(r.nearest("I",0),(-1,4))
        self.assertEqual(r.nearest("I",99),(1,10))
    def test_exact_stats_with_gaps_nonuniform_duplicate(self):
        d=np.array([[0,0],[.25,2],[1,4],[1,-10],[1.5,np.nan],[2,3],[4,3]],dtype="<f8")
        d.tofile(self.p/"a")
        r=self.runfile([dict(file="a",names=["I"])])
        s=r.stats("I",0,4)
        self.assertEqual(s["count"],6)
        self.assertEqual(s["total_count"],7)
        self.assertEqual((s["min"],s["max"]),(-10,4))
        self.assertAlmostEqual(s["duration"],3)
        self.assertAlmostEqual(s["integral"],.25+2.25+6)
        self.assertAlmostEqual(s["mean"],float(np.nanmean(d[:,1])))
        self.assertAlmostEqual(s["rms"],float(np.sqrt(np.nanmean(d[:,1]**2))))
        self.assertTrue(np.isnan(r.stats("I",5,6)["mean"]))
    def test_peak_budget_window_boundaries_and_live_index(self):
        n=100_017
        rng=np.random.default_rng(541)
        t=np.cumsum(rng.uniform(.5,1.5,n)); y=rng.normal(size=n)
        y[10003],y[80002]=8888,-9999
        d=np.column_stack((t,y,-y)).astype("<f8")
        d[:90_000].tofile(self.p/"a")
        r=self.runfile([dict(file="a",names=["I","V"])])
        for a,b,budget in [(8321,89313,117),(0,89001,4),(7777,8703,19),(111,159,70),
                           (123,74932,10),(123,30181,187),(87000,89999,3457)]:
            x,z = r.read("I",t[a],t[b],budget)
            self.assertLessEqual(x.size,budget)
            self.assertTrue(np.all(np.diff(x)>=0))
            self.assertEqual((x[0],x[-1]),(t[a],t[b]))
            self.assertEqual((min(z),max(z)),(min(y[a:b+1]),max(y[a:b+1])))
            np.testing.assert_array_equal(z,y[np.searchsorted(t,x)])
        with (self.p/"a").open("ab") as f: d[90000:].tofile(f)
        self.assertTrue(r.refresh())
        xx,zz=r.read("V",t[0],t[-1],32)
        self.assertEqual((min(zz),max(zz)),(-8888,9999))
        self.assertEqual(xx[-1],t[-1])
    def test_incomplete_tail_then_truncate_and_reindex(self):
        d=np.column_stack((np.arange(9999),np.arange(9999))).astype("<f8")
        d.tofile(self.p/"a")
        r=self.runfile([dict(file="a",names=["X"])])
        self.assertEqual(max(r.read("X",0,1e9,8)[1]),9998)
        d=d[:765].copy();d[300,1]=-2345;d.tofile(self.p/"a")
        self.assertTrue(r.refresh())
        self.assertEqual(min(r.read("X",0,1e9,8)[1]),-2345)
    def test_exact_raw_stream_snapshot_and_size_cap(self):
        n=500
        t=np.arange(n)*.125
        y=np.where(np.arange(n)%3,2.,-7.0)
        d=np.column_stack((t,y)).astype("<f8")
        d[:400].tofile(self.p/"a")
        r=self.runfile([dict(file="a",names=["I"])])
        with self.assertRaisesRegex(ValueError,"400 raw samples"):
            r.raw("I",-np.inf,np.inf,max_samples=32)
        gen=r.iter_raw("I",-np.inf,np.inf,chunk_samples=47)
        first=next(gen)
        with (self.p/"a").open("ab") as f: d[400:].tofile(f)
        self.assertTrue(r.refresh())
        pieces=[first]+list(gen)
        self.assertTrue(all(len(x)<=47 for x,v in pieces))
        np.testing.assert_array_equal(np.concatenate([v for x,v in pieces]),y[:400])
        x,v=r.raw("I",t[270],t[499],max_samples=230)
        np.testing.assert_array_equal(x,t[270:])
        np.testing.assert_array_equal(v,y[270:])

    def test_nan_inf_overview_and_random_windows(self):
        rng=np.random.default_rng(52)
        n=12001
        t=np.arange(n,dtype=float)
        y=rng.normal(size=n); y[1800:2500]=np.nan
        y[5000]=np.inf; y[10000]=-np.inf
        np.column_stack((t,y)).astype("<f8").tofile(self.p/"a")
        r=self.runfile([dict(file="a",names=["V"])])
        for _ in range(120):
            a,b=sorted(rng.choice(n,2,replace=False))
            budget=int(rng.choice([4,5,6,13,32,129,800,3000]))
            x,z=r.read("V",a,b,budget)
            self.assertLessEqual(x.size,budget)
            self.assertTrue(np.all(np.diff(x)>0))
            good=z[np.isfinite(z)]
            orig=y[a:b+1];orig=orig[np.isfinite(orig)]
            if len(orig):
                self.assertEqual((min(good),max(good)),(min(orig),max(orig)))
    def test_no_directory_escape(self):
        with self.assertRaises(ValueError):
            self.runfile([dict(file="../elsewhere.bin",names=["Y"])])


def benchmark():
    """Generate a representative log in bounded batches; never benchmarks GUI."""
    n=int(os.environ.get("FASTSCOPE_BENCH_ROWS","1000000"))
    c=int(os.environ.get("FASTSCOPE_BENCH_CHANNELS","32"))
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        names=["C%d"%i for i in range(c)]
        (p/"manifest.json").write_text(json.dumps(dict(version=1,groups=[dict(file="g.bin",names=names)])))
        with (p/"g.bin").open("wb") as f:
            for k in range(0,n,8192):
                t=np.arange(k,min(k+8192,n))*1.e-7
                m=np.empty((t.size,c+1),dtype="<f8")
                m[:,0]=t; m[:,1:]=np.sin(t[:,None]*np.arange(1,c+1)[None,:]*1.e5)
                m.tofile(f)
        with Run(p) as r:
            start=time.perf_counter()
            r.read(names[0],*r.bounds(),1600)
            cold=time.perf_counter()-start
            start=time.perf_counter()
            for name in names: r.read(name,*r.bounds(),1600)
            warm=time.perf_counter()-start
            lo,hi=r.bounds(); span=hi-lo
            pan=[]
            for left in (.137,.33,.579):
                start=time.perf_counter()
                for name in names: r.read(name,lo+span*left,lo+span*(left+.241),1600)
                pan.append(time.perf_counter()-start)
            print(f"rows={n} channels={c} raw_MB={(p/'g.bin').stat().st_size/1e6:.1f} "
                  f"cold_s={cold:.3f} warm_all_channels_s={warm:.3f} "
                  f"pan_24pct_all_channels_median_s={np.median(pan):.3f} budget=1600/channel")

if __name__=="__main__":
    if "--bench" in sys.argv: benchmark()
    else: unittest.main()
