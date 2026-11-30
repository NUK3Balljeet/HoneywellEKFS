"""Doppler + pseudorange experiments on the 11-25 run (reads the run CSVs only).

Shared crystal (RTL-SDR: one crystal clocks the ADC and the tuner):
  eps = fractional crystal error (true/nominal - 1)
  pseudorange: t_sample - rho/c = b + eps * (t - tm)          (mod 90 ms)
  Doppler:     f_meas - f_nom   = -(f_nom/c) * rho_dot - eps * f_LO  [+ per-satellite transmitter offset]
Optional dt = time-tag error (satellite states evaluated at t + dt).
"""
import csv, sys, math
import numpy as np

D = sys.argv[1]; C = 299792458.0; FRAME = 0.09; F_LO = 1625.8e6
A_, F_ = 6378137.0, 1/298.257223563; E2 = F_*(2-F_)
def ecef(lat, lon, h):
    la, lo = math.radians(lat), math.radians(lon); N = A_/math.sqrt(1-E2*math.sin(la)**2)
    return np.array([(N+h)*math.cos(la)*math.cos(lo), (N+h)*math.cos(la)*math.sin(lo), (N*(1-E2)+h)*math.sin(la)])
TRUTH = (44.98737, -93.23177); H = 279.0; SEED = (44.9799297, -93.2343712)
la, lo = map(math.radians, TRUTH)
EB = np.array([-math.sin(lo), math.cos(lo), 0]); NB = np.array([-math.sin(la)*math.cos(lo), -math.sin(la)*math.sin(lo), math.cos(la)])
O = ecef(*TRUTH, H)

eph, dop = {}, []
with open(f"{D}/channel3_doppler_observations.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        k = r['norad_id']; t = float(r['measurement_time_relative_s'])
        eph.setdefault(k, []).append([t] + [float(r[c]) for c in ('ecef_x_m','ecef_y_m','ecef_z_m','ecef_vx_m_s','ecef_vy_m_s','ecef_vz_m_s')])
        if len(sys.argv) > 2 and sys.argv[2] == 'navready' and float(r['measurement_time_relative_s']) < 607.0: continue  # run's navigation phase only
        dop.append((k, t, float(r['measured_rf_frequency_hz']) - float(r['nominal_frequency_hz']), float(r['nominal_frequency_hz'])))
eph = {k: np.array(sorted(v)) for k, v in eph.items()}
def state(k, t):
    a = eph[k]
    if t < a[0, 0] - 3 or t > a[-1, 0] + 3: return None
    t = min(max(t, a[0, 0]), a[-1, 0])
    i = int(np.clip(np.searchsorted(a[:, 0], t), 1, len(a)-1)); t0, t1 = a[i-1, 0], a[i, 0]; h = t1-t0
    if h <= 0 or h > 30: return None
    s = (t-t0)/h; p0, v0, p1, v1 = a[i-1, 1:4], a[i-1, 4:7], a[i, 1:4], a[i, 4:7]
    p = (2*s**3-3*s**2+1)*p0 + (s**3-2*s**2+s)*h*v0 + (-2*s**3+3*s**2)*p1 + (s**3-s**2)*h*v1
    v = ((6*s**2-6*s)*p0 + (3*s**2-4*s+1)*h*v0 + (-6*s**2+6*s)*p1 + (3*s**2-2*s)*h*v1)/h
    return p, v
SID = {'22': '43479', '74': '43249', '7': '43480'}; SATS = ['43479', '43249', '43480']
pr = []
with open(f"{D}/decoded_ira_review.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        k = SID.get(r['satellite_id'])
        if r['kind'] == 'IRA' and k:
            t = float(r['time_ms'])/1000
            if state(k, t-1.0) and state(k, t+1.0): pr.append((k, t))
dop = [d for d in dop if state(d[0], d[1]-1.0) and state(d[0], d[1]+1.0)]
tm = np.mean([p[1] for p in pr])
print(f"{len(pr)} pseudoranges, {len(dop)} Doppler points")

NAMES = ['E', 'N', 'b', 'eps', 'dt'] + [f'tx{k}' for k in SATS] + ['epsd', 'f0']
def residuals(p, use_pr, use_dop, b_ref):
    E, N, b, eps, dt = p[:5]; tx = dict(zip(SATS, p[5:8])); epsd = p[8]; f0 = p[9]
    x = O + E*EB + N*NB; out = []
    if use_pr:
        for k, t in pr:
            tau = 0.006
            for _ in range(3):
                s, _v = state(k, t + dt - tau); tau = np.linalg.norm(s - x)/C
            ph = t - tau
            pred = b + eps*(t - tm) + 0.5*epsd*(t - tm)**2
            r = (ph - pred + FRAME/2) % FRAME - FRAME/2
            out.append(r / SIG['pr'])
    if use_dop:
        for k, t, fd, fn in dop:
            s, v = state(k, t + dt - 0.006)
            u = (s - x)/np.linalg.norm(s - x)
            pred = -(fn/C)*(u @ v) - (eps + epsd*(t - tm))*F_LO + tx[k] + f0
            out.append((fd - pred) / SIG['dop'])
    return np.array(out)

SIG = {'pr': 1.85e-6, 'dop': 100.0}
def fit(free, use_pr, use_dop, fixed=None, label='', iters=12):
    se = ecef(*SEED, H) - O
    p = np.zeros(10); p[0], p[1] = se @ EB, se @ NB
    if fixed:
        for n, v in fixed.items(): p[NAMES.index(n)] = v
    if use_pr and 'b' in free:  # initial clock offset from the folded arrival phases
        x = O + p[0]*EB + p[1]*NB
        ph = np.array([(t - np.linalg.norm(state(k, t-0.006)[0]-x)/C) % FRAME for k, t in pr]); p[2] = np.median(ph)
    idx = [NAMES.index(n) for n in free]
    steps = {'E': 1.0, 'N': 1.0, 'b': 1e-8, 'eps': 1e-10, 'dt': 1e-3, 'epsd': 1e-13}
    mask = None
    for it in range(iters):
        r0 = residuals(p, use_pr, use_dop, None)
        if mask is None or it == 3:  # robust: drop >4 sigma outliers after a few iterations
            s = 1.4826*np.median(np.abs(r0)); mask = np.abs(r0) < max(4*s, 4) if it >= 3 else np.ones_like(r0, bool)
        J = np.zeros((len(r0), len(idx)))
        for j, i in enumerate(idx):
            q = p.copy(); hstep = steps.get(NAMES[i], 0.1); q[i] += hstep
            J[:, j] = (residuals(q, use_pr, use_dop, None) - r0)/hstep
        sc = np.linalg.norm(J[mask], axis=0); sc[sc == 0] = 1   # column scaling: parameters span ~14 orders of magnitude
        dx, *_ = np.linalg.lstsq(J[mask]/sc, -r0[mask], rcond=None); dx /= sc
        p[idx] += dx
        if np.hypot(*(dx[:2] if len(dx) >= 2 else [0, 0])) < 0.05 and it > 4: break
    r = residuals(p, use_pr, use_dop, None)[mask]
    chi = math.sqrt(np.mean(r**2))
    cov = np.linalg.inv(J[mask].T @ J[mask]) * chi**2
    sd = dict(zip([NAMES[i] for i in idx], np.sqrt(np.diag(cov))))
    E, N = p[0], p[1]
    extra = []
    if 'eps' in free or (fixed and 'eps' in fixed): extra.append(f"eps {p[3]*1e6:+.3f} ppm" + (f" ±{sd['eps']*1e6:.3f}" if 'eps' in sd else ' (fixed)'))
    if 'epsd' in free: extra.append(f"drift {p[8]*1e6*900:+.3f} ppm/900s ±{sd['epsd']*1e6*900:.3f}")
    if 'f0' in free: extra.append(f"Doppler offset {p[9]:+.0f} Hz ±{sd['f0']:.0f}")
    if 'dt' in free: extra.append(f"dt {p[4]:+.3f} s ±{sd['dt']:.3f}")
    if any(n.startswith('tx') for n in free): extra.append('tx ' + ', '.join(f"{k}:{p[5+i]:+.0f}Hz" for i, k in enumerate(SATS)))
    print(f"{label:58s} {N:+6.0f} m N {E:+6.0f} m E  |err| {math.hypot(E,N):5.0f} m   1σ N {sd['N']:4.0f} E {sd['E']:4.0f}   "
          f"used {mask.sum()}/{len(mask)}  " + '; '.join(extra))
    return p

EPS_PR = -0.572e-6
print("\n-- Pseudorange only (gives the crystal error) --")
ppr = fit(['E', 'N', 'b', 'eps'], True, False, label='Pseudorange')
ppr2 = fit(['E', 'N', 'b', 'eps', 'epsd'], True, False, label='Pseudorange + crystal drift')
print("\n-- Doppler only --")
p = fit(['E', 'N', 'eps'], False, True, label='Doppler, crystal error free')
r = residuals(p, False, True, None)*SIG['dop']; SIG['dop'] = 1.4826*np.median(np.abs(r)); print(f"   (Doppler residual robust sigma = {SIG['dop']:.0f} Hz, used as Doppler weight below)")
fit(['E', 'N', 'eps', 'epsd'], False, True, label='Doppler, crystal error + drift free')
fit(['E', 'N'], False, True, fixed={'eps': ppr[3]}, label='Doppler, crystal error FIXED from pseudorange')
fit(['E', 'N'], False, True, fixed={'eps': ppr2[3], 'epsd': ppr2[8]}, label='Doppler, crystal error+drift FIXED from pseudorange')
print("\n-- Joint: one crystal error shared by pseudorange timing and Doppler --")
fit(['E', 'N', 'b', 'eps'], True, True, label='Joint')
fit(['E', 'N', 'b', 'eps', 'epsd'], True, True, label='Joint + crystal drift')
fit(['E', 'N', 'b', 'eps', 'epsd', 'dt'], True, True, label='Joint + crystal drift + time-tag error')
fit(['E', 'N', 'b', 'eps', 'epsd', 'tx43479', 'tx43249', 'tx43480'], True, True, label='Joint + crystal drift + per-sat tx offset')
print("\n-- Joint, with a separate constant Doppler offset (tuner/transmitter) so only the crystal DRIFT is shared --")
fit(['E', 'N', 'b', 'eps', 'epsd', 'f0'], True, True, label='Joint + drift + Doppler offset')
fit(['E', 'N', 'b', 'eps', 'epsd', 'f0', 'dt'], True, True, label='Joint + drift + Doppler offset + time-tag')
fit(['E', 'N', 'f0'], False, True, fixed={'eps': -0.573e-6, 'epsd': 0.021e-6/900}, label='Doppler, crystal fixed from PR + Doppler offset')
fit(['E', 'N', 'tx43479', 'tx43249', 'tx43480'], False, True, fixed={'eps': -0.573e-6, 'epsd': 0.021e-6/900}, label='Doppler, crystal fixed from PR + per-sat offsets')