import numpy as np,sys,json
sys.path.insert(0,sys.argv[1]+'/work'); from common import *
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
S=sys.argv[1]; d=load(S); N=len(d['T']); fs=25
bad=np.load(S+'/work/badsec.npy')
def movmean(x,w):
    c=np.cumsum(np.pad(x,(w//2,w-w//2),mode='edge')); return (c[w:]-c[:-w])/w
Tsec=block_mean(d['T'],25); nsec=len(Tsec)
MODEL={'gy':(3600,0),'gz':(3600,1200),'az':(3600,-1200)}   # window s, lag s (validated by split-half CV)
M=60; mm=nsec//M; use=~bad[:mm*M].reshape(mm,M).any(1); use[:60]=False; half=np.arange(mm)<mm//2
corr={};coef={}
for a in ('gx','gy','gz','ax','ay','az'):
    x=d[a].copy()
    if a in MODEL:
        W,L=MODEL[a]; p=np.roll(movmean(Tsec,W),L)
        y=block_mean(block_mean(x,25),M); P=block_mean(p,M)
        k=np.linalg.lstsq(np.c_[np.ones(use.sum()),P[use]],y[use],rcond=None)[0][1]
        k1=np.linalg.lstsq(np.c_[np.ones((use&half).sum()),P[use&half]],y[use&half],rcond=None)[0][1]
        pf=np.repeat(p,25); pf=np.pad(pf,(0,N-len(pf)),mode='edge')
        x=x-k*(pf-pf.mean()); coef[a]=dict(k=float(k),k_first_half=float(k1),W=W,L=L)
        corr[a+'_halfonly']=d[a]-k1*(pf-pf.mean())
    corr[a]=x
# static calibration: level the frame (rotate mean gravity onto +z), remove constant gyro bias
amean=np.array([d[a].mean() for a in ('ax','ay','az')]); g=np.linalg.norm(amean)
tilt=np.degrees(np.arccos(amean[2]/g))
v=np.cross(amean/g,[0,0,1]); s=np.linalg.norm(v); c=amean[2]/g
vx=np.array([[0,-v[2],v[1]],[v[2],0,-v[0]],[-v[1],v[0],0]]); R=np.eye(3)+vx+vx@vx*((1-c)/s**2)
lev=R@amean
static=dict(accel_mean=amean.tolist(),g_meas=float(g),g_err_pct=float((g/G0-1)*100),tilt_deg=float(tilt),
            leveled=lev.tolist(),gyro_bias_degph={a:float(d[a].mean()) for a in ('gx','gy','gz')})
# time windows
i0=3600*fs   # drop first hour (warm-up settling)
taus_grid=np.unique(np.round(np.logspace(0,np.log10(20000),60)/TAU0)).astype(int)*TAU0
# quiet segments (in samples) after first hour
q=~bad.copy(); q[:3600]=False
edges=np.flatnonzero(np.diff(np.r_[0,q.astype(int),0])); segs=[(a*fs,b*fs) for a,b in zip(edges[::2],edges[1::2]) if b-a>=1800]
out={'static':static,'tempcoef':coef,'n_quiet_segments':len(segs),'quiet_hours':sum(b-a for a,b in segs)/fs/3600}
res={}
for a in ('gx','gy','gz','ax','ay','az'):
    t1,ad1,_=adev(d[a]-d[a].mean(),0.04,taus_grid)       # as originally reported (no clock fix)
    t2,ad2,_=adev(corr[a][i0:],TAU0,taus_grid)
    ad3,den=avar_segments(corr[a],TAU0,segs,t2)
    def summ(t,ad):
        ok=np.isfinite(ad); t=t[ok]; ad=ad[ok]
        arw=np.interp(0,np.log(t),ad); j=np.argmin(ad)
        return dict(at1s=float(arw),min=float(ad[j]),tau_min=float(t[j]),BI=float(ad[j]/0.664))
    res[a]=dict(raw=summ(t1,ad1),corrected=summ(t2,ad2),corrected_quiet=summ(t2,ad3))
    res[a]['curves']=(t1,ad1,t2,ad2,ad3)
# integrated drift (gyro), 1-s means, constant removed
drift={}
for a in ('gx','gy','gz'):
    r=block_mean(d[a][i0:],25); cc=block_mean(corr[a][i0:],25)
    h=block_mean(corr.get(a+'_halfonly',corr[a])[i0:],25)
    ang=lambda y: np.cumsum((y-y.mean()))/3600   # deg
    # honest: constant from first half only for the half-only model
    nh=len(h)//2; ang_h=np.cumsum(h-h[:nh].mean())/3600
    ang_r=np.cumsum(r-r[:nh].mean())/3600
    drift[a]=dict(raw=float(np.abs(ang(r)).max()),corrected=float(np.abs(ang(cc)).max()),
                  raw_firsthalf_bias=float(np.abs(ang_r).max()),corrected_firsthalf_model=float(np.abs(ang_h).max()))
    drift[a]['series']=(ang(r),ang(cc))
out['drift']={a:{k:v for k,v in drift[a].items() if k!='series'} for a in drift}
out['allan']={a:{k:v for k,v in res[a].items() if k!='curves'} for a in res}
json.dump(out,open(S+'/work/corrected_summary.json','w'),indent=1)
print(json.dumps(out,indent=1))
np.save(S+'/work/curves.npy',{a:res[a]['curves'] for a in res},allow_pickle=True)
np.save(S+'/work/drift.npy',{a:drift[a]['series'] for a in drift},allow_pickle=True)
