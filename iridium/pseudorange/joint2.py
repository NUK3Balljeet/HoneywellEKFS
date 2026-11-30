import numpy as np,sys
exec(open('../scripts/combo.py').read().split("# noise levels")[0])
from numpy.polynomial import legendre as L
TM=900.0; u=lambda t:2*t/TM-1
DEG=int(sys.argv[1]); DSHIFT=float(sys.argv[2]); SOLVED=len(sys.argv)>3; ALPHA=-1.0; SP=2e-3; SD=16.0
def res(p):
    x=np.zeros(7); x[0],x[1]=p[0],p[1]; x[5],x[6]=p[2],p[3]; x[4]=DSHIFT+(p[-1] if SOLVED else 0); c=p[4:len(p)-(1 if SOLVED else 0)]
    rp=f_pr(x)-L.legval(u(tP),c)
    e=L.legval(u(tD),L.legder(c))*(2/TM)*1e-3
    rd=f_dp(x)-ALPHA*e*fN
    return np.concatenate([rp/SP,rd/SD]),rp,rd
p=np.zeros(4+DEG+1+(1 if SOLVED else 0)); _,rp,rd=res(p); p[4]=np.median(rp)
for j,k in enumerate(sats): p[2+j]=np.median(rd[kD==k])
# fix slope init
p[5]=-0.572e-3*TM/2
_,rp,rd=res(p); p[4]+=np.median(rp)
for j,k in enumerate(sats): p[2+j]+=np.median(rd[kD==k])
for it in range(30):
    r0,_,_=res(p); J=np.zeros((len(r0),len(p)))
    for j in range(len(p)):
        dx=[1,1,.1,.1][j] if j<4 else (1e-3 if (SOLVED and j==len(p)-1) else 1e-6); p2=p.copy(); p2[j]+=dx; J[:,j]=-(res(p2)[0]-r0)/dx
    st,*_=np.linalg.lstsq(J,r0,rcond=None); p+=st
    if abs(st[:2]).max()<0.05: break
r0,rp,rd=res(p); cov=np.linalg.inv(J.T@J)*np.mean(r0**2); s=np.sqrt(np.diag(cov))
print(('dT %+.3f'%(DSHIFT+p[-1])+' (1sig %.3f) '%s[-1] if SOLVED else 'dT %+.3f fixed '%DSHIFT)+'deg %d JOINT PR+Doppler(xtal-linked): E %+6.0f N %+6.0f m (1sig %3.0f/%3.0f)  PR %.2f us, Dop %.1f Hz, total %.0f m'%(DEG,p[0],p[1],s[0],s[1],rp.std()*1e3,rd.std(),np.hypot(p[0],p[1])))
