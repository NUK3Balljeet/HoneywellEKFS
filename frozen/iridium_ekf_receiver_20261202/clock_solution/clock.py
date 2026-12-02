"""Offline, stationary Iridium paging-phase and Doppler experiment. SI units."""
import csv
import copy
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import least_squares
from sgp4 import omm
from sgp4.api import Satrec

C = 299792458.
OMEGA = 7.2921151467e-5
A = 6378137.
E2 = 6.6943799901413165e-3
H = 336.
ERA = datetime(2025, 2, 14, 18, 14, 17, tzinfo=timezone.utc).timestamp()
PERIOD = 194.4


def read_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def wrap(x, period):
    return (x + period / 2) % period - period / 2


def xyz(ll):
    lat, lon = np.radians(ll)
    n = A / np.sqrt(1 - E2 * np.sin(lat)**2)
    return np.array([(n + H) * np.cos(lat) * np.cos(lon),
                     (n + H) * np.cos(lat) * np.sin(lon),
                     (n * (1 - E2) + H) * np.sin(lat)])


def local_scale(ll):
    lat = np.radians(ll[0])
    v = 1 - E2 * np.sin(lat)**2
    return np.radians([A * (1-E2)/v**1.5 + H, (A/np.sqrt(v) + H)*np.cos(lat)])


def rotate(p, angle):
    c, s = np.cos(angle), np.sin(angle)
    x, y, z = p.T
    return np.column_stack((c*x+s*y, -s*x+c*y, z))


class Orbit:
    def __init__(self, rec, zero, span):
        # Small Julian-date fraction preserves local subsecond time resolution.
        t = np.arange(-420., span + 425., 4.)
        day, sod = divmod(zero, 86400)
        jd0 = 2440587.5 + day
        f = (sod + t) / 86400.
        error, p, _ = rec.sgp4_array(np.full_like(t, jd0), f)
        if np.any(error):
            raise ValueError('SGP4 propagation failed')
        centuries = ((jd0 - 2451545.) + f)/36525.
        gmst = (67310.54841 + (876600.*3600 + 8640184.812866)*centuries
                + .093104*centuries**2 - 6.2e-6*centuries**3)
        self.path = CubicSpline(t, 1000*rotate(p, gmst*(2*np.pi/86400)), extrapolate=False)


def groups(ids):
    return [(k, np.flatnonzero(ids == k)) for k in np.unique(ids)]


def geometry(orbits, t, ids, ll):
    """Retarded range and receive-time range rate for a stationary receiver."""
    rx = xyz(ll)
    rng = np.empty(len(t))
    rate = np.empty(len(t))
    for k, m in groups(ids):
        path = orbits[k].path
        tr = t[m]
        tau = np.linalg.norm(path(tr)-rx, axis=1)/C
        for _ in range(2):
            p = rotate(path(tr-tau), OMEGA*tau)
            distance = np.linalg.norm(p-rx, axis=1)
            tau = distance/C
        los = (p-rx)/distance[:, None]
        vel = rotate(path(tr-tau, 1), OMEGA*tau)
        radial = (vel*los).sum(axis=1)
        spin = OMEGA * (los[:, 0]*p[:, 1] - los[:, 1]*p[:, 0])
        rng[m], rate[m] = distance, radial/(1+(radial-spin)/C)
    return rng, rate


def id_map(folder):
    votes = defaultdict(Counter)
    for r in read_rows(folder/'ira_seed_events.csv'):
        if r['norad_status'] == 'confirmed' and r['nearest_norad_id']:
            votes[int(r['decoded_satellite_id'])][int(r['nearest_norad_id'])] += 1
    return {s: c.most_common(1)[0][0] for s, c in votes.items()}


class Run:
    def __init__(self, root, day, tle_file=None):
        self.folder = next((root/'runs').glob('*2026'+day+'_*'))
        self.zero = int(json.loads((self.folder/'capture.utc_model.json').read_text())[
            'sample_zero_utc_estimate_ns'])*1e-9
        tle = tle_file or root/'tle'/('tle11_26_26' if day == '1125' else 'tle11_29_26')
        omms = {int(r['NORAD_CAT_ID']): r for r in read_rows(tle)
                if abs(float(r['MEAN_MOTION'])-1440/100.4) < .04}
        rows = [r for r in read_rows(self.folder/'channel3_doppler_observations.csv')
                if int(r['norad_id']) in omms]
        mapping = id_map(self.folder)
        decoded = [r for r in read_rows(self.folder/'decoded_ira_review.csv')
                   if r.get('header_id_usable','1') != '0']
        ira = [(float(r['time_ms'])/1000, mapping.get(int(r['satellite_id']))) for r in decoded]
        ira = [(t, k) for t, k in ira if k in omms]
        ids = set(int(r['norad_id']) for r in rows) | {k for _, k in ira}
        # Count co-slot vehicles once. This bundle's tone data contain only 166.
        if 43570 in ids and 41921 in ids:
            rows = [r for r in rows if int(r['norad_id']) != 41921]
            ira = [(t,k) for t,k in ira if k != 41921]
            ids.discard(41921)
        self.dt = np.array([float(r['time_s']) for r in rows])
        self.dk = np.array([int(r['norad_id']) for r in rows])
        self.hz = np.array([float(r['measured_doppler_hz']) for r in rows])
        self.carrier = float(rows[0]['nominal_frequency_hz'])
        self.it = np.array([t for t,_ in ira])
        self.ik = np.array([k for _,k in ira])
        rf = [r for r in decoded if mapping.get(int(r['satellite_id'])) in ids]
        self.ira_hz=np.array([float(r['nominal_channel7_offset_hz']) for r in rf])
        self.ira_carrier=np.median([float(r['frequency_hz'])-float(r['nominal_channel7_offset_hz'])
                                    for r in rf])
        self.orbits, self.raan = {}, {}
        for k in ids:
            sat = Satrec()
            omm.initialize(sat, omms[k])
            self.orbits[k] = Orbit(sat, self.zero, max(self.dt.max(), self.it.max()))
            self.raan[k] = float(omms[k]['RA_OF_ASC_NODE'])
        # Cold position starting guess from median sampled spacecraft direction.
        # No roof, old park, broadcast beam center or calibration position.
        p = np.concatenate([self.orbits[k].path(self.dt[m]) for k,m in groups(self.dk)])
        x,y,z = np.median(p, axis=0)
        self.seed = np.degrees([np.arctan2(z,np.hypot(x,y)),np.arctan2(y,x)])
        ims_file=self.folder/'decoded_ims_review.csv'
        self.ims = [r for r in (read_rows(ims_file) if ims_file.exists() else [])
                    if r['group']=='A' and r['bch_complete']=='1'
                    and 1 <= int(r['superframe_block']) <= 9 and 1 <= int(r['frame']) <= 48]

    def phases(self, shift=0.):
        t = np.array([float(r['time_s']) for r in self.ims])
        slot = np.array([240*(int(r['superframe_block'])-1)+int(r['frame'])-1 for r in self.ims])
        return t, wrap(wrap(self.zero-ERA, PERIOD)+t + shift - .09*slot, PERIOD)

    def ira_tones(self):
        view=copy.copy(self)
        view.dt,view.dk,view.hz,view.carrier=self.it,self.ik,self.ira_hz,self.ira_carrier
        return view


def paging(run, shift=0., mask=None):
    """Median labelled receive phase. No fitted UTC phase or roof input.

    The point correction is the midpoint of a geometric + slot interval.
    Its interval is conditional on the explicit Era-3 phase hypothesis.
    """
    t, p = run.phases(shift)
    if mask is not None:
        p,t = p[mask],t[mask]
    if len(p)==0:
        raise ValueError('No complete acquisition-group headers in this interval')
    center = np.angle(np.mean(np.exp(2j*np.pi*p/PERIOD)))*PERIOD/(2*np.pi)
    p = center + wrap(p-center, PERIOD)
    med = np.median(p)
    # Bound visible slant ranges using actual orbital radii, ellipsoid extremes.
    radii = np.concatenate([np.linalg.norm(o.path(t), axis=1) for o in run.orbits.values()])
    r_min = A*np.sqrt(1-E2)+H
    tau_lo = (min(radii)-(A+H))/C
    tau_hi = np.sqrt(max(radii)**2-r_min**2)/C
    # Conservative bracket for the header marker anywhere in the simplex slot.
    lo, hi = med - tau_hi - .02032, med - tau_lo
    return dict(b=(lo+hi)/2, low=lo, high=hi, raw=med, n=len(p),
                p05=np.percentile(p,5), p95=np.percentile(p,95),
                first=t.min(), last=t.max())


def stable_start(run):
    """Compare labelled phase to the final superframe and detect gross changes."""
    t,p = run.phases()
    q = paging(run)
    end = np.median(p[t>=t.max()-PERIOD])
    bad = abs(wrap(p-end,PERIOD)) > q['high']-q['low']
    return float(t[bad].max()+PERIOD) if bad.any() else 0.


def design(ids, t, drift=False):
    cols = [(ids==k).astype(float) for k in np.unique(ids)]
    if drift:
        cols.append((t - np.mean(t))/1000.)
    return np.column_stack(cols)


def robust_fit(fun,jac,z,cutoff):
    """Iteratively reweighted Gauss-Newton after a least-squares initialization."""
    z = least_squares(fun,z,jac=jac,x_scale='jac',max_nfev=60).x
    for _ in range(400):
        r = fun(z)
        weights = np.sqrt(cutoff/np.maximum(cutoff,abs(r)))
        step = np.linalg.lstsq(jac(z)*weights[:,None],-r*weights,rcond=None)[0]
        z = z + step
        if np.max(abs(step)) < .0002:
            break
    else:
        raise RuntimeError('Robust fit failed to converge')
    return z


def fit_tones(run, y=None, mask=None, shift=0., seed=None, fixed_b=None,
              noise=None, drift=False):
    """Fit tone shape after eliminating independent constant TX biases.

    Synthetic fits use Gaussian likelihood. Real tones use Huber residuals.
    Coordinates are local metres for numerical conditioning.
    """
    mask = np.ones(len(run.dt),bool) if mask is None else mask
    t,k = run.dt[mask],run.dk[mask]
    y = run.hz[mask] if y is None else np.asarray(y)[mask]
    ref = run.seed if seed is None else np.asarray(seed)
    scale = local_scale(ref)
    X = design(k,t,drift)
    nbase = 3 if fixed_b is None else 2
    def predict(z):
        ll = ref + z[:2]/scale
        b = z[2] if fixed_b is None else fixed_b
        return -run.carrier/C*geometry(run.orbits,t+shift-b,k,ll)[1]
    z = np.zeros(nbase+X.shape[1])
    def residual(z):
        return predict(z) + X @ z[nbase:] - y
    def jac(z):
        h = [1.,1.,.01][:nbase]
        eye = np.eye(len(z))
        geo = [(predict(z+step*eye[i])-predict(z-step*eye[i]))/(2*step)
               for i,step in enumerate(h)]
        return np.column_stack(geo+[X])
    z[nbase:] = np.linalg.lstsq(X,y-predict(z),rcond=None)[0]
    if noise is None:
        z = robust_fit(residual,jac,z,25.)
    else:
        opt = least_squares(residual,z,jac=jac,x_scale='jac',max_nfev=140,
                            ftol=1e-11,xtol=1e-11)
        if not opt.success:
            raise RuntimeError(opt.message)
        z = opt.x
    ll = ref + z[:2]/scale
    j = jac(z)
    errors = residual(z)
    mad = 1.4826*np.median(abs(errors-np.median(errors)))
    if noise is None:
        j = j[abs(errors)<=25.]
    # SVD of the design itself retains the weak single-pass clock direction.
    u,s,vh = np.linalg.svd(j,full_matrices=False)
    identified = s > s[0]*max(j.shape)*np.finfo(float).eps
    cov = (vh[identified].T/s[identified]**2)@vh[identified] * (noise or mad)**2
    for column in np.flatnonzero((vh[~identified]**2).sum(axis=0)>1e-12):
        cov[column,column] = np.inf
    return dict(ll=ll,b=z[2] if fixed_b is None else fixed_b,cov=cov,
                sigma=np.sqrt(cov[2,2]) if nbase==3 else None,
                corr=cov[0,2]/np.sqrt(cov[0,0]*cov[2,2]) if nbase==3 else None,
                n=len(t), mad=mad, residual=errors)


def cross_ranges(run,b,shift=0.,max_gap=21.6,mask=None,seed=None,details=False,free_delays=False):
    """Difference simultaneous paths, interpolating each reference spacecraft.

    A pair must bracket the target burst in sample time. The interpolation
    cancels a common receiver timing phase and its local linear drift.
    """
    t,k = run.it,run.ik
    if mask is None:
        mask = np.ones(len(t),bool)
    left,right,target = [],[],[]
    for sat,m0 in groups(k):
        m = m0[mask[m0]]
        m = m[np.argsort(t[m])]
        if len(m) < 2:
            continue
        n = np.flatnonzero((k!=sat)&mask)
        pos = np.searchsorted(t[m],t[n])
        ok = (pos>0)&(pos<len(m))
        n,pos = n[ok],pos[ok]
        a,c = m[pos-1],m[pos]
        ok = (t[c]-t[a]<=max_gap) & (t[c]>t[a])
        left.extend(a[ok]); right.extend(c[ok]); target.extend(n[ok])
    if len(target)<3:
        raise ValueError('Insufficient overlapping burst arcs')
    a,c,n = (np.array(x) for x in (left,right,target))
    w = (t[n]-t[a]) / (t[c]-t[a])
    ref = run.seed if seed is None else np.asarray(seed)
    scale=local_scale(ref)
    dobs = C*(wrap(t[n]-t[a],.09) - w*wrap(t[c]-t[a],.09))
    free = b is None
    ng = 3 if free else 2
    delays = np.empty((len(n),0))
    if free_delays:
        # Only differences lie in the design. SVD removes one unobservable
        # common delay per connected component of the satellite-pair graph.
        labels=np.unique(np.r_[k[n],k[a]])
        incidence=(k[n,None]==labels).astype(float)-(k[a,None]==labels).astype(float)
        u,s,_=np.linalg.svd(incidence,full_matrices=False)
        delays=u[:,s>s[0]*1e-12]
    def fun(z):
        bias = z[2] if free else b
        rho = geometry(run.orbits,t+shift-bias,k,ref+z[:2]/scale)[0]
        return rho[n]-rho[a]-w*(rho[c]-rho[a])-dobs+delays@z[ng:]
    def jac(z):
        steps = [1.,1.,.01] if free else [1.,1.]
        return np.column_stack([(fun(z+h*v)-fun(z-h*v))/(2*h)
                                for h,v in zip(steps,np.eye(len(z)))]+[delays])
    z = robust_fit(fun,jac,np.zeros(ng+delays.shape[1]),C*2e-6)
    j = jac(z)
    if np.linalg.matrix_rank(j)<len(z):
        raise ValueError('Overlapping paths lack independent geometric information')
    ll = ref+z[:2]/scale
    if details:
        return dict(ll=ll, b=z[2] if free else b, residual=fun(z), jac=j, count=len(n),
                    satellites=np.unique(np.r_[k[n],k[a]]),
                    pairs=np.unique(np.sort(np.stack((k[a],k[n]),axis=1)),axis=0),
                    times=t[n], span=(min(t[a]),max(t[c])), condition=np.linalg.cond(j))
    return ll,fun(z),len(n)


def navigate(run,shift=0.,clock_mask=None,tone_mask=None,seed=None,noise=None,channel3=None):
    """The clock uses labelled paging headers. Position uses identified RF.

    channel3=(view, y) chooses synthetic or archived Channel 3 Doppler instead
    of the independently identified ring-alert carrier measurements.
    """
    q=paging(run,shift,clock_mask)
    view,y=(run.ira_tones(),None) if channel3 is None else channel3
    use=np.ones(len(view.dt),bool) if tone_mask is None else tone_mask
    if len(np.unique(view.dk[use]))<2:
        f=fit_tones(view,y=y,mask=use,shift=shift,seed=seed,noise=noise)
        return dict(status='SINGLE_PASS_UNQUALIFIED',b=None,paging_candidate=q,
                    geometry_sigma=f['sigma'],geometry_corr=f['corr'],ll=None)
    # With the real captures the allowed coarse date/stamp fixes the 194.4-s
    # ambiguity. In the no-time-prior synthetic test use RF geometry for cycle.
    b=q['b']
    if noise is not None:
        coarse=fit_tones(view,y=y,mask=use,shift=shift,seed=seed,noise=noise)
        if 3*coarse['sigma']>=PERIOD/2:
            return dict(status='CYCLE_UNRESOLVED',b=None,paging_candidate=q,ll=None)
        b+=PERIOD*round((coarse['b']-b)/PERIOD)
    d=fit_tones(view,y=y,mask=use,shift=shift,seed=seed,fixed_b=b,noise=noise,drift=True)
    return dict(status='CONDITIONAL_ON_PAGING_PHASE',b=b,paging=q,ll=d['ll'],mad_hz=d['mad'])


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('day',choices=['1125','1129','1130'])
    parser.add_argument('--orbits',type=Path)
    parser.add_argument('--mode',choices=['paging-rf','crossing'],default='paging-rf')
    parser.add_argument('--start',type=float,help='Use observations at or after this sample time in seconds')
    args=parser.parse_args()
    orbit_file=args.orbits
    if orbit_file is None and args.day=='1130':
        orbit_file=Path(__file__).with_name('tle11_30_26.csv')
    run=Run(args.bundle,args.day,orbit_file)
    if args.mode=='paging-rf':
        start=stable_start(run) if args.start is None else args.start
        times,_=run.phases()
        result=navigate(run,clock_mask=times>=start,tone_mask=run.it>=start)
    else:
        start=0. if args.start is None else args.start
        p=cross_ranges(run,None,mask=run.it>=start,details=True)
        result=dict(status='ASSUMES_COMMON_IRA_PHASE',b=p['b'],ll=p['ll'],contrasts=p['count'])
    print(json.dumps(dict(result,start_s=start),indent=2,default=lambda v:v.tolist()))
