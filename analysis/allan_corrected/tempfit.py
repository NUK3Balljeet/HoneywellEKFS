import numpy as np,sys,json
sys.path.insert(0,sys.argv[1]+'/work'); from common import *
S=sys.argv[1]; d=load(S)
# 1-s means (25 samples)
sec={k:block_mean(v,25) for k,v in d.items()}
n=len(sec['T']); t=np.arange(n)
# disturbance mask: 1-s deviation from 5-min running median, 10xMAD on any axis
def runmed(x,w):
    # approx running median via 10-s blocks then median filter
    b=block_mean(x,10); k=w//10; pad=np.pad(b,(k//2,k//2),mode='edge')
    from numpy.lib.stride_tricks import sliding_window_view as sw
    med=np.median(sw(pad,k+1 if k%2==0 else k)[:len(b)],axis=1)
    return np.repeat(med,10)[:len(x)] if len(np.repeat(med,10))>=len(x) else np.pad(np.repeat(med,10),(0,len(x)-len(b)*10),mode='edge')
bad=np.zeros(n,bool)
for a in ('gx','gy','gz','ax','ay','az'):
    x=sec[a]; med=runmed(x,300); raw=d[a][:n*25].reshape(n,25)
    pk=np.abs(raw-med[:,None]).max(1)
    bad|=pk>(0.36*3600 if a[0]=='g' else 0.06)
# dilate +-120 s
from numpy.lib.stride_tricks import sliding_window_view as sw
bd=np.pad(bad,(120,120)); bad2=sw(bd,241).any(1)
print('flagged s',bad.sum(),'dilated',bad2.sum())
np.save(S+'/work/badsec.npy',bad2)
# temperature proxies
def movmean(x,w):
    if w<=1: return x.copy()
    c=np.cumsum(np.pad(x,(w//2,w-w//2),mode='edge')); return (c[w:]-c[:-w])/w
Ws=[1,120,300,600,1200,1800,3600,5400,7200,10800]; Ls=[-1200,-600,-300,0,300,600,1200,1800]
def proxy(W,L):
    p=movmean(sec['T'],W); return np.roll(p,L) if L>=0 else np.roll(p,L)  # p(t-L)
# fit on 60-s means, excluding first hour and flagged minutes
M=60; mm=n//M
use=~bad2[:mm*M].reshape(mm,M).any(1); use[:60]=False
half=np.arange(mm)<mm//2
res={}
for a in ('gx','gy','gz','ax','ay','az'):
    y=block_mean(sec[a],M)
    best=None
    def cvscore(P):
        sc=0;base=0
        for tr,te in ((half,~half),(~half,half)):
            A=np.c_[np.ones((tr&use).sum()),P[tr&use]]
            c,k=np.linalg.lstsq(A,y[tr&use],rcond=None)[0]
            r=y[te&use]-k*P[te&use]
            # variance of 10-min means of residual (drift metric)
            r10=block_mean(r-r.mean(),10); b10=block_mean(y[te&use]-y[te&use].mean(),10)
            sc+=np.var(r10); base+=np.var(b10)
        return sc,base
    for W in Ws:
        for L in Ls:
            P=block_mean(proxy(W,L),M)
            sc,base=cvscore(P)
            if best is None or sc<best[0]: best=(sc,W,L,base)
    sc,W,L,base=best
    P=block_mean(proxy(W,L),M)
    A=np.c_[np.ones(use.sum()),P[use]]; c,k=np.linalg.lstsq(A,y[use],rcond=None)[0]
    # also integer-T, no-lag CV for comparison
    sc0,_=cvscore(block_mean(sec['T'],M))
    # fit on first half only (for honest drift check)
    A1=np.c_[np.ones((half&use).sum()),P[half&use]]; k1=np.linalg.lstsq(A1,y[half&use],rcond=None)[0][1]
    res[a]=dict(W=W,L=L,k=float(k),k_first_half=float(k1),cv_drift_var_corr=float(sc),cv_drift_var_raw=float(base),cv_drift_var_intT=float(sc0))
    print(a,res[a])
json.dump(res,open(S+'/work/tempfit.json','w'),indent=1)
