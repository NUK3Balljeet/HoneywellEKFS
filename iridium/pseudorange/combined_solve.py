import csv,sys,numpy as np
from sgp4.api import Satrec
from sgp4 import omm
C=299792458.0; WE=7.2921151467e-5
tle={}
for f in omm.parse_csv(open('tle.txt')):
    s=Satrec(); omm.initialize(s,f); tle[int(f['NORAD_CAT_ID'])]=s
T0=1795666835108209003*1e-9
lat,lon,h=np.radians(44.98737),np.radians(-93.23177),279.0
a=6378137.0;e2=6.69437999014e-3;Nn=a/np.sqrt(1-e2*np.sin(lat)**2)
rx0=np.array([(Nn+h)*np.cos(lat)*np.cos(lon),(Nn+h)*np.cos(lat)*np.sin(lon),(Nn*(1-e2)+h)*np.sin(lat)])
E_=np.array([-np.sin(lon),np.cos(lon),0]); N_=np.array([-np.sin(lat)*np.cos(lon),-np.sin(lat)*np.sin(lon),np.cos(lat)])
def gmst(jd): return np.radians((280.46061837+360.98564736629*(jd-2451545.0))%360)
def ecef(s,ut):
    jd=2440587.5+ut/86400.0; j0=np.floor(jd-0.5)+0.5
    e,r,v=s.sgp4(j0,jd-j0); th=gmst(jd); c,sn=np.cos(th),np.sin(th); r=np.array(r)*1e3
    return np.array([c*r[0]+sn*r[1],-sn*r[0]+c*r[1],r[2]])
idm={'22':43479,'7':43480,'74':43249}
pr=[(float(x['time_ms'])/1e3,idm[x['satellite_id']]) for x in csv.DictReader(open('ira.csv')) if x['satellite_id'] in idm]
dp=[(float(x['time_s']),int(x['norad_id']),float(x['measured_doppler_hz']),float(x['nominal_frequency_hz'])) for x in csv.DictReader(open('dop.csv'))]
# precompute sat states on a Delta grid by linearization: p(t+D)=p+vD+0.5aD^2
def state(k,ut):
    p=ecef(tle[k],ut); p1=ecef(tle[k],ut+0.5); p0=ecef(tle[k],ut-0.5)
    return p,(p1-p0),(p1-2*p+p0)/0.25
PRS=[(t,k)+state(k,T0+t-0.005) for t,k in pr]
DPS=[(t,k,f,fn)+state(k,T0+t) for t,k,f,fn in dp]
tP=np.array([x[0] for x in PRS]); PP=np.array([x[2] for x in PRS]); PV=np.array([x[3] for x in PRS]); PA=np.array([x[4] for x in PRS])
tD=np.array([x[0] for x in DPS]); kD=np.array([x[1] for x in DPS]); fD=np.array([x[2] for x in DPS]); fN=np.array([x[3] for x in DPS])
DP=np.array([x[4] for x in DPS]); DV=np.array([x[5] for x in DPS]); DA=np.array([x[6] for x in DPS])
meas=np.mod(tP*1e3,90.0)
# robust: drop Doppler outliers vs a per-sat smooth fit (cubic in time)
keep=np.ones(len(tD),bool)
for k in set(kD):
    m=kD==k; c=np.polyfit(tD[m],fD[m],5); r=fD[m]-np.polyval(c,tD[m]); mad=np.median(abs(r))*1.4826
    idx=np.where(m)[0]; keep[idx[abs(r)>5*mad]]=False
print('Doppler outliers dropped:',(~keep).sum(),'of',len(keep))
tD,kD,fD,fN,DP,DV,DA=[a[keep] for a in (tD,kD,fD,fN,DP,DV,DA)]
sats=sorted(set(kD))
# params: E N b(ms) d(ms/s) D(s) fo_sat1 fo_sat2 (Hz)
def f_pr(x):
    e,n,b,d,D=x[:5]; rx=rx0+e*E_+n*N_
    # light time ~ use tau from range, re-evaluate position at t - tau via velocity
    p=PP+PV*D+0.5*PA*D*D; r=np.linalg.norm(p-rx,axis=1); tau=r/C-0.005
    p=p-PV*tau[:,None]; w=WE*(r/C); p=np.stack([p[:,0]+w*p[:,1],p[:,1]-w*p[:,0],p[:,2]],1)
    r=np.linalg.norm(p-rx,axis=1)
    pred=b+d*tP+r/C*1e3
    return np.mod(meas-pred+45,90)-45     # ms residual
def f_dp(x):
    e,n,b,d,D=x[:5]; fo=dict(zip(sats,x[5:])); rx=rx0+e*E_+n*N_
    p=DP+DV*D+0.5*DA*D*D; v=DV+DA*D; los=(p-rx)/np.linalg.norm(p-rx,axis=1)[:,None]
    rr=np.sum(v*los,1)
    pred=np.array([fo[k] for k in kD])-fN*rr/C
    return fD-pred   # Hz
def solve(use_pr,use_dp,solveD,x0=None,sp=None,sd=None):
    x=np.array(x0 if x0 is not None else [0,0,0,0,0]+[0]*len(sats),float)
    free=[0,1]+([2,3] if use_pr else [])+([4] if solveD else [])+([5,6] if use_dp else [])
    if use_pr and x0 is None: x[2]=np.median(f_pr(x))
    if use_dp and x0 is None:
        r=f_dp(x)
        for j,k in enumerate(sats): x[5+j]=np.median(r[kD==k])
    for it in range(25):
        rs=[];Js=[]
        for use,fn,sg in ((use_pr,f_pr,sp),(use_dp,f_dp,sd)):
            if not use: continue
            r0=fn(x); J=np.zeros((len(r0),len(free)))
            for j,i in enumerate(free):
                dx=[1,1,1e-5,1e-7,1e-3,0.1,0.1][i]; x2=x.copy(); x2[i]+=dx; J[:,j]=-(fn(x2)-r0)/dx
            rs.append(r0/sg); Js.append(J/sg)
        r=np.concatenate(rs); J=np.vstack(Js)
        st,*_=np.linalg.lstsq(J,r,rcond=None); x[free]+=st
        if np.abs(st[:2]).max()<0.05 and (not solveD or abs(st[free.index(4)])<1e-4): break
    cov=np.linalg.inv(J.T@J)*max(1,np.mean(r**2))
    sig=dict(zip(free,np.sqrt(np.diag(cov))))
    out={'E':x[0],'N':x[1],'sE':sig[0],'sN':sig[1]}
    if solveD: out['D']=x[4]; out['sD']=sig[4]
    if use_pr: out['prRMS_us']=f_pr(x).std()*1e3
    if use_dp: out['dpRMS_Hz']=f_dp(x).std()
    return x,out
# noise levels from single-type fits
_,o=solve(True,False,False,sp=1,sd=1); sp=o['prRMS_us']/1e3
_,o=solve(False,True,False,sp=1,sd=1); sd=o['dpRMS_Hz']
print('noise: PR %.2f us, Doppler %.1f Hz'%(sp*1e3,sd))
for name,up,ud,sD in [('PR only',1,0,0),('Doppler only (free TX offsets)',0,1,0),('PR + Doppler',1,1,0),('PR only, solve time',1,0,1),('Doppler only, solve time',0,1,1),('PR + Doppler, solve time',1,1,1)]:
    x,o=solve(up,ud,sD,sp=sp,sd=sd)
    print('%-32s E %+6.0f N %+6.0f m (1sig %4.0f/%4.0f)'%(name,o['E'],o['N'],o['sE'],o['sN']),
      (' time offset %+.3f s (1sig %.3f)'%(o['D'],o['sD']) if sD else ''),
      ' '.join('%s=%.2f'%(k,v) for k,v in o.items() if 'RMS' in k))
x=np.zeros(7); r=f_dp(x); print('fo at truth (Hz):',{k:round(np.median(r[kD==k]),1) for k in sats})
x,o=solve(False,True,False,sp=sp,sd=sd); print('fo at Doppler-only solution:',x[5:])
# Doppler with offsets FIXED at truth-calibrated values (circular, like the team's run), solve E,N,(D)
def solve_fixed(solveD):
    x=np.zeros(7); r=f_dp(x)
    for j,k in enumerate(sats): x[5+j]=np.median(r[(kD==k)&(tD<700)])
    free=[0,1]+([4] if solveD else [])
    for it in range(20):
        r0=f_dp(x); J=np.zeros((len(r0),len(free)))
        for j,i in enumerate(free):
            dx=[1,1,0,0,1e-3][i]; x2=x.copy(); x2[i]+=dx; J[:,j]=-(f_dp(x2)-r0)/dx
        st,*_=np.linalg.lstsq(J,r0,rcond=None); x[free]+=st
    return x
for sD in (0,1):
    x=solve_fixed(sD); print('Doppler, offsets calibrated on truth before 700 s:','E %+.0f N %+.0f'%(x[0],x[1]),'D %+.3f'%x[4] if sD else '')
