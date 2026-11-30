import csv,sys,numpy as np
from sgp4.api import Satrec
from sgp4 import omm
C=299792458.0
tle={int(f['NORAD_CAT_ID']):None for f in []}
for f in omm.parse_csv(open('tle.txt')):
    s=Satrec(); omm.initialize(s,f); tle[int(f['NORAD_CAT_ID'])]=s
f,T0=sys.argv[1],float(sys.argv[2])*1e-9
lat,lon,h=np.radians(44.98737),np.radians(-93.23177),279.0
a=6378137.0;e2=6.69437999014e-3;N=a/np.sqrt(1-e2*np.sin(lat)**2)
rx=np.array([(N+h)*np.cos(lat)*np.cos(lon),(N+h)*np.cos(lat)*np.sin(lon),(N*(1-e2)+h)*np.sin(lat)])
def gmst(jd):
    return np.radians((280.46061837+360.98564736629*(jd-2451545.0))%360)
def satecef(s,ut):
    jd=2440587.5+ut/86400.0; j0=np.floor(jd-0.5)+0.5
    e,r,v=s.sgp4(j0,jd-j0); th=gmst(jd); c,sn=np.cos(th),np.sin(th); r=np.array(r)*1e3
    return np.array([c*r[0]+sn*r[1],-sn*r[0]+c*r[1],r[2]])
rows=[x for x in csv.DictReader(open(f)) if x['ecef_x_km']]
# map ids: candidates near decoded position, pick the one whose phase is most self-consistent
def phases(k,xs):
    out=[]
    for x in xs:
        ta=T0+float(x['time_ms'])/1e3; tau=0.005
        for _ in range(3):
            p=satecef(tle[k],ta-tau); tau=np.linalg.norm(p-rx)/C
        out.append(np.mod(float(x['time_ms'])-tau*1e3,90.0))
    return np.array(out)
ids={}
for sid in set(x['satellite_id'] for x in rows):
    xs=[x for x in rows if x['satellite_id']==sid]; x=xs[len(xs)//2]
    ut=T0+float(x['time_ms'])/1e3; pd=np.array([float(x['ecef_x_km']),float(x['ecef_y_km']),float(x['ecef_z_km'])])*1e3
    cands=[k for k in tle if np.linalg.norm(satecef(tle[k],ut)-pd)<3000e3]
    if len(xs)<3: continue
    tt=np.array([float(x['time_ms'])/1e3 for x in xs]); best=None
    for k in cands:
        ph=phases(k,xs); ph=np.mod(ph-np.median(ph)+45,90)-45
        r=ph-np.polyval(np.polyfit(tt,ph,1),tt); sc=r.std()*1e3
        if best is None or sc<best[1]: best=(k,sc)
    ids[sid]=(best[0],0,len(xs),round(best[1],1))
print('id map (iridium id -> NORAD, km from decoded pos, n):',ids)
t=[];ph=[];sv=[]
for x in rows:
    if x['satellite_id'] not in ids: continue
    k=ids[x['satellite_id']][0]
    ta=T0+float(x['time_ms'])/1e3; tau=0.005
    for _ in range(4):
        p=satecef(tle[k],ta-tau); w=7.2921151467e-5*tau
        p=np.array([np.cos(w)*p[0]+np.sin(w)*p[1],-np.sin(w)*p[0]+np.cos(w)*p[1],p[2]])
        tau=np.linalg.norm(p-rx)/C
    t.append(float(x['time_ms'])/1e3); ph.append(np.mod(float(x['time_ms'])-tau*1e3,90.0)); sv.append(k)
t=np.array(t);ph=np.array(ph);sv=np.array(sv)
# unwrap phase around median to avoid wrap
ph=np.mod(ph-np.median(ph)+45,90)-45
A=np.vstack([np.ones_like(t),t]).T; x,*_=np.linalg.lstsq(A,ph,rcond=None); res=(ph-A@x)*1e3
print('N=%d span %.0f s  common bias+drift: drift %.3f us/s, resid RMS %.1f us, max %.0f us'%(len(t),t.max()-t.min(),x[1]*1e3,res.std(),abs(res).max()))
# successive-difference check within each sat (robust to drift)
for k in set(sv):
    m=sv==k; tt=t[m]; rr=res[m]
    print('  NORAD',k,'n',m.sum(),'resid RMS %.1f us'%rr.std())
# quantization check: residual phase jumps between consecutive bursts of same sat
Q=94/2.024e6*1e6  # us per dropped chunk
for k in set(sv):
    m=np.where(sv==k)[0]; tt=t[m]; pp=ph[m]*1e3
    d=np.diff(pp); dt=np.diff(tt)
    # remaining (lost) time = -d (samples missing make arrival appear earlier)
    frac=np.mod(d/Q+0.5,1)-0.5
    print('  NORAD',k,'jumps(us) first 8:',np.round(d[:8],1),' frac-of-94-sample RMS %.3f (uniform=0.289)'%frac.std(), 'mean jump/s %.0f us/s'%(np.median(d/dt)))
# ---- repair (for lossy runs) + position solve
repair=len(sys.argv)>3 and sys.argv[3]=='repair'
E_=np.array([-np.sin(lon),np.cos(lon),0]); N_=np.array([-np.sin(lat)*np.cos(lon),-np.sin(lat)*np.sin(lon),np.cos(lat)])
tms=[];kk=[]
for x in rows:
    if x['satellite_id'] in ids: tms.append(float(x['time_ms'])); kk.append(ids[x['satellite_id']][0])
tms=np.array(tms);kk=np.array(kk)
def rng(e,n,k,tm):
    r0=rx+e*E_+n*N_; ta=T0+tm/1e3; tau=0.005
    for _ in range(3):
        p=satecef(tle[k],ta-tau); w=7.2921151467e-5*tau
        p=np.array([np.cos(w)*p[0]+np.sin(w)*p[1],-np.sin(w)*p[0]+np.cos(w)*p[1],p[2]]); tau=np.linalg.norm(p-r0)/C
    return tau*1e3
def resid(xv):
    e,n,b,d=xv
    pred=np.array([rng(e,n,k,tm) for k,tm in zip(kk,tms)])+b+d*tms/1e3
    r=np.mod(tms-pred+45,90)-45
    if repair:  # remove whole 94-sample chunks lost between consecutive bursts (per sat, cumulative)
        Qm=Q/1e3
        order=np.argsort(tms); r2=r.copy(); off=0.0; last=None
        for i in order:
            v=r[i]-off
            if last is not None:
                j=np.round((v-last)/Qm); off+=j*Qm; v-=j*Qm
            r2[i]=v; last=v
        r=r2
    return r
xv=np.array([0.,0.,0.,0.]); xv[2]=np.median(resid(xv))
for it in range(12):
    r=resid(xv); J=np.zeros((len(r),4))
    for j,dx in enumerate([10,10,1e-4,1e-6]):
        x2=xv.copy();x2[j]+=dx;J[:,j]=(resid(x2)-r)/dx*-1
    st,*_=np.linalg.lstsq(J,r,rcond=None); xv+=st
r=resid(xv); cov=np.linalg.inv(J.T@J)*r.var()
print('  PSEUDORANGE FIX%s: E %+.0f m, N %+.0f m (1-sigma %.0f/%.0f m), resid RMS %.1f us'%(' (drop-repaired)' if repair else '',xv[0],xv[1],*np.sqrt(np.diag(cov))[:2],r.std()*1e3))
