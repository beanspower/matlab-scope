"""Exact, chunked waveform measurements over observed samples in an inclusive interval."""
import math
import numpy as np

def measure(run,channel,start,stop,threshold=None,mode='auto'):
    """Do not extrapolate beyond observed samples. Never bridge nonfinite values.
    Period = mean complete rise/fall/rise duration; frequency its reciprocal.
    Widths/duties use the identical cycle population; duties are percentages.
    Equal timestamps contribute zero area. Instantaneous coincident edges do
    not define a measurable pulse. Default ZOH for exact 0/1; otherwise linear.
    """
    if mode not in ('auto','linear','zoh'):raise ValueError('mode must be auto, linear, or zoh')
    if threshold is not None and not math.isfinite(threshold):raise ValueError('threshold must be finite')
    lo,hi=math.inf,-math.inf;count=rows=0;binary=True
    for t,v in run.iter_raw(channel,start,stop):
        rows+=len(v); vv=v[np.isfinite(v)]
        if len(vv):
            count+=len(vv);lo=min(lo,float(vv.min()));hi=max(hi,float(vv.max()))
            if binary:binary=not np.any((vv!=0)&(vv!=1))
    interp=('zoh' if binary and count else 'linear') if mode=='auto' else mode
    th=float(threshold) if threshold is not None else (.5*lo+.5*hi if count else None)
    out=dict.fromkeys('min max mean rms pp integral period_s frequency_hz ton_s toff_s duty_pos duty_neg'.split())
    out.update(count=count,rows=rows,mode=interp,threshold=th,cycles=0,valid_duration_s=0.)
    if not count:return out
    out.update(min=lo,max=hi,pp=hi-lo)
    # Scale before squaring: large but finite raw values should have finite RMS.
    scale=max(abs(lo),abs(hi)) or 1.;dt_total=area=sq=on=off=0.;cycles=seg=0
    last=None;hist=(np.empty(0),np.empty(0,dtype=bool),np.empty(0,dtype=np.int64));remaining=rows
    for t,v in run.iter_raw(channel,start,stop):
        if not remaining:break
        t,v=t[:remaining],v[:remaining];remaining-=len(v)
        if not len(v):continue
        if last is not None:t=np.r_[last[0],t];v=np.r_[last[1],v]
        last=t[-1],v[-1]
        a,b=v[:-1],v[1:];dt=np.diff(t)
        if np.any(dt<0) or not np.all(np.isfinite(t)):raise ValueError('timestamps must be finite and ordered')
        good=np.isfinite(a)&np.isfinite(b)
        u=a[good]/scale;w=b[good]/scale;d=dt[good];dt_total+=float(d.sum())
        y=u if interp=='zoh' else (u+w)*.5
        y2=u*u if interp=='zoh' else (u*u+u*w+w*w)/3.
        area+=float(np.sum(d*y));sq+=float(np.sum(d*y2))
        rise=(a<th)&(b>=th);edges=good&(rise|((a>=th)&(b<th)))
        # Segments reset at gaps. Carry only two prior edges to the next chunk.
        ids=seg+np.cumsum(~good,dtype=np.int64)
        if len(ids):seg=int(ids[-1])
        if not np.any(edges):continue
        time=t[1:][edges] if interp=='zoh' else t[:-1][edges]+dt[edges]*((th/scale-a[edges]/scale)/(b[edges]/scale-a[edges]/scale))
        times=np.r_[hist[0],time];up=np.r_[hist[1],rise[edges]];ids=np.r_[hist[2],ids[edges]]
        valid=up[:-2]&~up[1:-1]&up[2:]&(ids[:-2]==ids[2:])&(times[:-2]<times[1:-1])&(times[1:-1]<times[2:])
        if np.any(valid):
            on+=float(np.sum((times[1:-1]-times[:-2])[valid]));off+=float(np.sum((times[2:]-times[1:-1])[valid]));cycles+=int(np.count_nonzero(valid))
        hist=(times[-2:].copy(),up[-2:].copy(),ids[-2:].copy())
    if remaining:raise ValueError('recording changed during interval measurement; retry')
    out.update(valid_duration_s=dt_total,cycles=cycles)
    if dt_total>0:out.update(mean=area/dt_total*scale,rms=math.sqrt(max(0.,sq/dt_total))*scale,integral=area*scale)
    if cycles:
        p=(on+off)/cycles
        out.update(period_s=p,frequency_hz=1./p,ton_s=on/cycles,toff_s=off/cycles,duty_pos=100.*(on/(on+off)),duty_neg=100.*(off/(on+off)))
    return out
