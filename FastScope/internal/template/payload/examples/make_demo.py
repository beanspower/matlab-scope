"""Generate deterministic, synthetic power-converter traces for FastScope.
No MATLAB needed. Data are not from a real converter.
"""
import argparse
import json
from pathlib import Path
import time
import numpy as np

def generate(path, n=1_000_000, channels=8, live=False, variable=False):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=False)
    if channels < 4:
        raise ValueError("At least four channels")
    names = ["Vds", "Id", "Gate", "Vout"] + ["Signal%d" % (i+1) for i in range(channels-4)]
    manifest = {"version": 1, "groups": [{"file": "group0.bin", "names": names}],
                "label": "Synthetic demo (not a real measurement)"}
    (path/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    chunk = max(1, min(65536, 2_000_000//(channels+1)))
    with (path/"group0.bin").open("wb") as f:
        for k in range(0, n, chunk):
            idx = np.arange(k, min(n,k+chunk), dtype=np.float64)
            t = idx*1e-8
            if variable:
                t += 2e-9*np.sin(idx/5.0)
            phase = np.remainder(t*100_000, 1)
            gate = phase < .32
            result = np.empty((len(t), channels+1), dtype="<f8")
            result[:,0] = t
            result[:,1] = np.where(gate, 0.5, 380+25*np.exp(-phase*20)*np.sin(phase*150))
            result[:,2] = np.where(gate, phase*8, 0)
            result[:,3] = gate*10
            result[:,4] = 12+0.018*np.sin(t*2*np.pi*100000)+0.1*np.exp(-t*600)
            for c in range(5, channels+1):
                result[:,c] = np.sin(t*2*np.pi*(1000+c*700))*(c/5)
            if k <= n//2 < k+len(t):
                result[n//2-k,1] = 525.0
            result.tofile(f)
            f.flush()
            if live:
                time.sleep(.025)
    (path/"done").touch()
    print("Run:", path, "rows:", n, "channels:", channels, "file bytes:", (path/"group0.bin").stat().st_size)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", help="New, nonexistent run directory")
    p.add_argument("--points", type=int, default=1_000_000)
    p.add_argument("--channels", type=int, default=8)
    p.add_argument("--live", action="store_true")
    p.add_argument("--variable", action="store_true")
    args=p.parse_args()
    if args.points < 1 or args.channels < 4:
        p.error("positive points and at least four channels required")
    generate(args.directory,args.points,args.channels,args.live,args.variable)
