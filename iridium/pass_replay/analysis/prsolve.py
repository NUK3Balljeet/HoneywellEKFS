"""Solve the antenna position from ring-alert pseudoranges alone (no Doppler, true position NOT used in the solve).
Unknowns: east, north (height fixed at 279 m as in the run), clock offset (mod 90 ms), clock drift.
Reads the run CSVs read-only."""
import csv, sys, math
import numpy as np

D = sys.argv[1]; C = 299792458.0; FRAME = 0.09
A_, F_ = 6378137.0, 1/298.257223563; E2 = F_*(2-F_)
def ecef(lat, lon, h):
    la, lo = math.radians(lat), math.radians(lon); N = A_/math.sqrt(1-E2*math.sin(la)**2)
    return np.array([(N+h)*math.cos(la)*math.cos(lo), (N+h)*math.cos(la)*math.sin(lo), (N*(1-E2)+h)*math.sin(la)])
TRUTH = (44.98737, -93.23177); H = 279.0
SEED = (44.9799297, -93.2343712)  # the run's own initial guess (navigation_settings.ini)
def enu_basis(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    e = np.array([-math.sin(lo), math.cos(lo), 0]); n = np.array([-math.sin(la)*math.cos(lo), -math.sin(la)*math.sin(lo), math.cos(la)])
    return e, n
O = ecef(*TRUTH, H); EB, NB = enu_basis(*TRUTH)

eph = {}
with open(f"{D}/channel3_doppler_observations.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        eph.setdefault(r['norad_id'], []).append([float(r['measurement_time_relative_s'])] + [float(r[c]) for c in ('ecef_x_m','ecef_y_m','ecef_z_m','ecef_vx_m_s','ecef_vy_m_s','ecef_vz_m_s')])
eph = {k: np.array(sorted(v)) for k, v in eph.items()}
def satpos(k, t):
    a = eph[k]
    if t < a[0, 0] or t > a[-1, 0]: return None
    i = int(np.clip(np.searchsorted(a[:, 0], t), 1, len(a)-1)); t0, t1 = a[i-1, 0], a[i, 0]; h = t1-t0
    if h <= 0 or h > 30: return None
    s = (t-t0)/h; p0, v0, p1, v1 = a[i-1, 1:4], a[i-1, 4:7], a[i, 1:4], a[i, 4:7]
    return (2*s**3-3*s**2+1)*p0 + (s**3-2*s**2+s)*h*v0 + (-2*s**3+3*s**2)*p1 + (s**3-s**2)*h*v1
SID = {'22': '43479', '74': '43249', '7': '43480'}
M = []
with open(f"{D}/decoded_ira_review.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        k = SID.get(r['satellite_id'])
        if r['kind'] == 'IRA' and k:
            t = float(r['time_ms'])/1000
            if satpos(k, t - 0.007) is not None and satpos(k, t) is not None:
                M.append((k, t))
t = np.array([m[1] for m in M]); ks = [m[0] for m in M]; tm = t.mean()

def ranges(x):
    out = []
    for k, ti in zip(ks, t):
        tau = 0.006
        for _ in range(3):
            tau = np.linalg.norm(satpos(k, ti - tau) - x)/C
        out.append(tau*C)
    return np.array(out)

def solve(seed_en, use=None, label=''):
    use = np.ones(len(t), bool) if use is None else use
    en = np.array(seed_en, float); b = None
    for it in range(15):
        x = O + en[0]*EB + en[1]*NB
        rho = ranges(x)
        ph = (t - rho/C) % FRAME
        ref = np.median(ph[use]) if b is None else b
        ph = ref + ((ph - ref + FRAME/2) % FRAME) - FRAME/2          # resolve the 90 ms ambiguity against current clock
        pred = (b if b is not None else ref) + (d if b is not None else 0)*(t - tm)
        # Jacobian: d(ph)/d(en) = +(unit LOS from sat to antenna . dir)/C  (ph = t - rho/C)
        u = []
        for k, ti, r_ in zip(ks, t, rho):
            s = satpos(k, ti - r_/C); u.append((x - s)/np.linalg.norm(x - s))
        u = np.array(u)
        # model: t - rho(x)/c = b + d (t - tm)  ->  linearised: (u.e/c) dE + (u.n/c) dN + db + dd (t - tm) = residual
        J = np.column_stack([(u @ EB)/C, (u @ NB)/C, np.ones_like(t), t - tm])
        if b is None:  # first pass: estimate clock only
            cc, *_ = np.linalg.lstsq(J[use][:, 2:], ph[use], rcond=None); b, d = cc; continue
        res = ph - (b + d*(t - tm))
        dx, *_ = np.linalg.lstsq(J[use], res[use], rcond=None)
        en += dx[:2]; b += dx[2]; d += dx[3]
        if np.hypot(*dx[:2]) < 0.01: break
    x = O + en[0]*EB + en[1]*NB; rho = ranges(x)
    ph = (t - rho/C) % FRAME; ph = b + ((ph - b + FRAME/2) % FRAME) - FRAME/2
    res = ph - (b + d*(t - tm))
    sig = res[use].std()
    cov = np.linalg.inv(J[use].T @ J[use]) * sig**2
    print(f"{label}: {use.sum()} pseudoranges -> error vs true antenna: {en[1]:+.0f} m N, {en[0]:+.0f} m E (total {np.hypot(*en):.0f} m); "
          f"1-sigma N {math.sqrt(cov[1,1]):.0f} m, E {math.sqrt(cov[0,0]):.0f} m; residual rms {sig*1e6:.2f} us ({sig*C:.0f} m); drift {d*1e6:.3f} ppm")
    return en

se = ecef(*SEED, H) - O; seed_en = (se @ EB, se @ NB)
print(f"run's initial guess is {seed_en[1]:+.0f} m N, {seed_en[0]:+.0f} m E of the true antenna")
solve(seed_en, label='All 3 satellites')
for k in sorted(set(ks)):
    solve(seed_en, np.array([kk == k for kk in ks]), label=f'Only NORAD {k}')
solve((3000, -3000), label='All 3, started 4 km away')
