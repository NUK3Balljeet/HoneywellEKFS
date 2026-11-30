import numpy as np
CLK=1+373e-6           # Arduino clock 373 ppm slow -> true time longer
TAU0=0.04*CLK
G0=9.80665
def load(S):
    z=np.load(S+'/work/run.npz')
    d={}
    for a in ('gx','gy','gz'): d[a]=z[a].astype(float)/16*3600   # deg/h
    for a in ('ax','ay','az'): d[a]=z[a].astype(float)*0.01      # m/s^2
    d['T']=z['bno_temp_c'].astype(float)
    return d
def block_mean(x,n):
    m=len(x)//n; return x[:m*n].reshape(m,n).mean(1)
def adev(y,tau0,taus=None):
    """overlapping ADEV of rate series y"""
    N=len(y)
    th=np.concatenate([[0],np.cumsum(y)])*tau0
    if taus is None:
        ms=np.unique(np.round(np.logspace(0,np.log10((N-1)//4),90)).astype(int))
    else: ms=np.unique(np.maximum(1,np.round(np.asarray(taus)/tau0).astype(int)))
    ms=ms[2*ms<N]
    out=[];K=[]
    for m in ms:
        d=th[2*m:]-2*th[m:-m]+th[:-2*m]
        out.append(np.sum(d*d)/(2*(m*tau0)**2*len(d))); K.append(len(d))
    return ms*tau0,np.sqrt(np.array(out)),np.array(K)
def avar_segments(y,tau0,segs,taus):
    """weighted-average AVAR over quiet segments (start,end index)"""
    num=np.zeros(len(taus)); den=np.zeros(len(taus))
    for a,b in segs:
        seg=y[a:b]
        th=np.concatenate([[0],np.cumsum(seg)])*tau0
        for i,t in enumerate(taus):
            m=int(round(t/tau0))
            if 2*m>=len(seg)//4*2 or len(seg)<9*m: continue
            d=th[2*m:]-2*th[m:-m]+th[:-2*m]
            num[i]+=np.sum(d*d)/(2*(m*tau0)**2); den[i]+=len(d)
    with np.errstate(invalid='ignore'):
        return np.sqrt(num/den),den
