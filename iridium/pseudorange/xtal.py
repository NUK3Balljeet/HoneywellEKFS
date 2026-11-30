import numpy as np,sys
src=open('../scripts/combo.py').read().split("# noise levels")[0]
exec(src)
from numpy.polynomial import legendre as L
TM=900.0
def u(t): return 2*t/TM-1
DEG=int(sys.argv[1]) if len(sys.argv)>1 else 4
# PR with polynomial clock: params E,N,c0..cDEG (ms)
def pr_res(p):
    x=np.zeros(7); x[0],x[1]=p[0],p[1]
    r=f_pr(x)  # meas - range term (b=d=0)
    return r-L.legval(u(tP),p[2:])
p=np.zeros(2+DEG+1); p[2]=np.median(pr_res(p))
for it in range(20):
    r0=pr_res(p); J=np.zeros((len(r0),len(p)))
    for j in range(len(p)):
        dx=1 if j<2 else 1e-5; p2=p.copy(); p2[j]+=dx; J[:,j]=-(pr_res(p2)-r0)/dx
    st,*_=np.linalg.lstsq(J,r0,rcond=None); p+=st
r=pr_res(p); print('PR clock poly deg %d: E %+.0f N %+.0f  resid %.2f us'%(DEG,p[0],p[1],r.std()*1e3))
cder=L.legder(p[2:])  # d(ms)/du
def eps(t): return L.legval(u(t),cder)*(2/TM)*1e-3   # s/s
e=eps(tD); print('clock rate over Doppler span: %.4f..%.4f ppm, variation %.4f ppm -> %.1f Hz at 1626 MHz'%(e.min()*1e6,e.max()*1e6,(e.max()-e.min())*1e6,(e.max()-e.min())*1.626e9))
np.save('eps_D.npy',e)
# Doppler with crystal correction alpha*(eps-mean)*fN, alpha free or fixed
def dp_res(q,alpha_free):
    x=np.zeros(7); x[0],x[1]=q[0],q[1]; x[5],x[6]=q[2],q[3]
    a=q[4] if alpha_free else ALPHA
    return f_dp(x)-a*(e-e.mean())*fN
def solve_dp(alpha_free,start=(0,0)):
    q=np.array([start[0],start[1],0,0,0.0]); r=dp_res(q,alpha_free)
    for j,k in enumerate(sats): q[2+j]=np.median(r[kD==k])
    n=5 if alpha_free else 4
    for it in range(25):
        r0=dp_res(q,alpha_free); J=np.zeros((len(r0),n))
        for j in range(n):
            dx=[1,1,.1,.1,.01][j]; q2=q.copy(); q2[j]+=dx; J[:,j]=-(dp_res(q2,alpha_free)-r0)/dx
        st,*_=np.linalg.lstsq(J,r0,rcond=None); q[:n]+=st
    r=dp_res(q,alpha_free); cov=np.linalg.inv(J.T@J)*r.var(); s=np.sqrt(np.diag(cov))
    return q,r.std(),s
for ALPHA in (0.0,1.0,-1.0):
    q,rs,s=solve_dp(False); print('Doppler, crystal corr alpha=%+.0f: E %+6.0f N %+6.0f (1sig %.0f/%.0f)  resid %.1f Hz'%(ALPHA,q[0],q[1],s[0],s[1],rs))
q,rs,s=solve_dp(True); print('Doppler, alpha free: alpha %.2f±%.2f  E %+.0f N %+.0f resid %.1f Hz'%(q[4],s[4],q[0],q[1],rs))
