"""Read a generated run, validate peak preservation & print actual wall times."""
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"viewer"))
from fastscope.data import Run

def verify(path):
    r=Run(path)
    r.refresh()
    bounds=r.bounds()
    assert bounds and len(r.channels)>=4
    t0,t1=bounds
    print(f"Channels: {len(r.channels)}; time range: {t0:.9g} to {t1:.9g}s")
    t=perf_counter()
    x,y=r.read("Vds",t0,t1,max_points=2048)
    cold=perf_counter()-t
    assert len(x)<=2048 and np.max(y)==525.0, (len(x),np.max(y))
    print(f"Cold Vds overview: {cold:.3f}s; {len(x)} displayed points; peak {np.max(y)} V")
    t=perf_counter()
    for name in r.channels:
        x,y=r.read(name,t0,t1,max_points=2048)
        assert len(x)<=2048
    print("Warm full-channel overview: %.3fs"%(perf_counter()-t))
    middle=(t0+t1)/2
    t=perf_counter()
    x,y=r.read("Vds",middle-5e-6,middle+5e-6,max_points=2048)
    small=perf_counter()-t
    assert np.max(y)==525.0
    print(f"Zoom +/- 5 us: {small:.3f}s, {len(x)} raw points")
    print("Pass (one synthetic dataset; not target Windows/Simulink or GUI performance).")

if __name__=="__main__":
    verify(sys.argv[1])
