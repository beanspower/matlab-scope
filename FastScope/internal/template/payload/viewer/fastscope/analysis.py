"""Raw-sample analysis helpers; never operate on display-decimated arrays."""
import csv
import numpy as np

def _xy(t,y):
    t=np.asarray(t,dtype=float).ravel(); y=np.asarray(y,dtype=float).ravel()
    if len(t)!=len(y): raise ValueError("time/value length mismatch")
    if len(t) and (not np.all(np.isfinite(t)) or np.any(np.diff(t)<0)):
        raise ValueError("timestamps must be finite and sorted")
    return t,y

def estimate_frequency(t,y,level=None):
    """Median interval between rising threshold crossings. Returns number of complete intervals."""
    t,y=_xy(t,y)
    finite=np.isfinite(y)
    if finite.sum()<3: raise ValueError("not enough finite samples")
    if not finite.all(): raise ValueError("missing/nonfinite values in frequency range")
    if level is None:
        level=(np.min(y[finite])+np.max(y[finite]))/2
    idx=np.flatnonzero(finite[:-1] & finite[1:] & (y[:-1]<level) & (y[1:]>=level))
    if len(idx)<2: raise ValueError("need at least two rising crossings")
    times=t[idx]+(level-y[idx])/(y[idx+1]-y[idx])*(t[idx+1]-t[idx])
    diffs=np.diff(times)
    if np.any(diffs<=0): raise ValueError("ambiguous repeated crossings")
    period=float(np.median(diffs))
    return {"frequency_hz":1/period,"period_s":period,"cycles":len(diffs),"threshold":float(level),
            "min_period_s":float(np.min(diffs)), "max_period_s":float(np.max(diffs))}

def spectrum(t,y,max_samples=1_000_000,*,window='hann',remove_dc=True):
    """One-sided peak amplitude in signal units, not RMS/PSD. Hz from time in seconds.
    Periodic FFT windows; coherent-gain correction is exact for resolved bin-centred tones.
    Variable time steps use linear interpolation on N evenly spaced points spanning the
    original endpoints. Its Nyquist is a grid property, not evidence of source bandwidth.
    """
    from operator import index
    cap=min(1_000_000,index(max_samples))
    if not 4<=np.size(t)<=cap: raise ValueError(f"FFT 需 4–{cap} 个原始样本；请调整区间。")
    t,y=_xy(t,y)
    if not np.isfinite(y).all(): raise ValueError("FFT 区间存在 NaN/Inf；请改选连续有效区间。")
    dt=np.diff(t)
    if not np.all(dt>0): raise ValueError("FFT 时间戳必须严格递增；请避开重复时间戳。")
    n=len(t);avg=(t[-1]-t[0])/(n-1)
    if not (np.isfinite(avg) and avg>0 and np.isfinite(1./avg)):raise ValueError("FFT 采样间隔超出有效范围。")
    uniform=np.allclose(dt,avg,rtol=1e-5,atol=avg*1e-8)
    if not uniform:y=np.interp(np.linspace(t[0],t[-1],n),t,y)
    windows={'hann':np.hanning,'hamming':np.hamming,'blackman':np.blackman,'rectangular':None}
    if window not in windows:raise ValueError("未知 FFT 窗函数：%s"%window)
    w=windows[window]
    # Generate one full periodic window by dropping the duplicated endpoint.
    w=np.ones(n) if w is None else w(n+1)[:-1]
    if remove_dc:y=y-np.mean(y)
    amp=np.abs(np.fft.rfft(y*w))/np.sum(w)
    amp[1:(None if n%2 else -1)]*=2
    if not np.isfinite(amp).all():raise ValueError("FFT 幅值超出数值范围。")
    return np.fft.rfftfreq(n,avg),amp,not uniform

def calculate(t_a,y_a,t_b,y_b,operation):
    """Arithmetic on equal grids or linear interpolation of B at A's samples in overlap.
    Returns t, y, interpolated. No eval, extrapolation or silent divide by zero.
    For digital edge signals, use equal grids rather than interpolation.
    """
    ta,a=_xy(t_a,y_a); tb,b=_xy(t_b,y_b)
    if not len(ta) or not len(tb): raise ValueError("empty operand")
    aligned=np.array_equal(ta,tb)
    if not aligned:
        if len(tb)<2 or np.any(np.diff(tb)<=0):
            raise ValueError("interpolation requires unique B timestamps")
        valid=(ta>=tb[0])&(ta<=tb[-1]); ta,a=ta[valid],a[valid]
        if not len(ta): raise ValueError("operands have no common time range")
        b=np.interp(ta,tb,b)
    ops={"+":np.add,"-":np.subtract,"*":np.multiply,"/":np.divide}
    if operation not in ops:raise ValueError("unsupported operation")
    with np.errstate(invalid="ignore",divide="ignore",over="ignore"):
        out=ops[operation](a,b)
    if operation=="/": out=np.where(b==0,np.nan,out)
    return ta,out,not aligned

def write_csv(path,iterator,name):
    """Stream raw samples by chunk; fail rather than overwrite an existing file."""
    rows=0
    with open(path,"x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f); writer.writerow(["time_s",name])
        for t,y in iterator:
            t,y=_xy(t,y);writer.writerows(zip(t,y));rows+=len(t)
    return rows
