"""Pseudorange feasibility test on the 11-25 run (read-only on the run CSVs).

Idea: Iridium ring alerts sit on a 90 ms frame grid. If the satellite transmits them on that grid,
then (arrival_time - range/c) mod 90 ms should be a constant receiver clock offset, plus a slow drift
from the RTL-SDR crystal. The scatter left after removing offset+drift is roughly the pseudorange noise.
"""
import csv, sys, math
import numpy as np

D = sys.argv[1]
C = 299792458.0
FRAME = 0.09

def ecef(lat, lon, h):
    a = 6378137.0; f = 1/298.257223563; e2 = f*(2-f)
    la, lo = math.radians(lat), math.radians(lon)
    N = a/math.sqrt(1-e2*math.sin(la)**2)
    return np.array([(N+h)*math.cos(la)*math.cos(lo), (N+h)*math.cos(la)*math.sin(lo), (N*(1-e2)+h)*math.sin(la)])

ANT = ecef(44.98737, -93.23177, 279.0)

# satellite ECEF from the Doppler file (computed by the run at its own time tags)
eph = {}
with open(f"{D}/channel3_doppler_observations.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        k = r['norad_id']
        eph.setdefault(k, {'sid': r['satellite_id']}).setdefault('rows', []).append(
            [float(r['measurement_time_relative_s'])] + [float(r[c]) for c in ('ecef_x_m','ecef_y_m','ecef_z_m','ecef_vx_m_s','ecef_vy_m_s','ecef_vz_m_s')])
for k, v in eph.items():
    v['a'] = np.array(sorted(v['rows']))
# ring-alert satellite ID -> NORAD (checked against decoded spacecraft positions and the orbit tracks)
sid2norad = {'22': '43479', '74': '43249', '7': '43480'}

def satpos(k, t):
    """Cubic Hermite interpolation between the two bracketing ephemeris points (positions + velocities)."""
    a = eph[k]['a']
    if t < a[0, 0] or t > a[-1, 0]:
        return None
    i = int(np.clip(np.searchsorted(a[:, 0], t), 1, len(a) - 1))
    t0, t1 = a[i-1, 0], a[i, 0]; h = t1 - t0
    if h <= 0 or h > 30:
        return None
    s = (t - t0) / h
    p0, v0, p1, v1 = a[i-1, 1:4], a[i-1, 4:7], a[i, 1:4], a[i, 4:7]
    h00 = 2*s**3 - 3*s**2 + 1; h10 = s**3 - 2*s**2 + s; h01 = -2*s**3 + 3*s**2; h11 = s**3 - s**2
    return h00*p0 + h10*h*v0 + h01*p1 + h11*h*v1

ira = []
with open(f"{D}/decoded_ira_review.csv", newline='') as fh:
    for r in csv.DictReader(fh):
        if r['kind'] != 'IRA':
            continue
        ira.append((float(r['time_ms']) / 1000.0, r['satellite_id'], float(r['snr_db']), r['timestamp_basis']))
print('ring alerts:', len(ira), ' timestamp bases:', sorted({x[3] for x in ira}))

rows = []
for t, sid, snr, _ in ira:
    k = sid2norad.get(sid)
    if k is None:
        continue
    tau = 0.006
    for _ in range(3):  # light-time iteration
        p = satpos(k, t - tau)
        if p is None:
            break
        rho = np.linalg.norm(p - ANT)
        tau = rho / C
    if p is None:
        continue
    rows.append((k, t, rho, snr, ((t - rho / C) % FRAME)))
print('matched to a satellite with ephemeris:', len(rows))

out = []
allt, allr, allk = [], [], []
for k in sorted({r[0] for r in rows}):
    R = np.array([[r[1], r[2], r[3], r[4]] for r in rows if r[0] == k])
    t, rho, snr, ph = R.T
    ph = np.unwrap(ph * 2 * np.pi / FRAME) * FRAME / (2 * np.pi)  # remove 90 ms wraps
    A = np.vstack([np.ones_like(t), t - t.mean()]).T
    coef, *_ = np.linalg.lstsq(A, ph, rcond=None)
    res = ph - A @ coef
    mad = 1.4826 * np.median(np.abs(res - np.median(res)))
    good = np.abs(res) < 5 * max(mad, 1e-7)
    coef2, *_ = np.linalg.lstsq(A[good], ph[good], rcond=None)
    res2 = ph[good] - A[good] @ coef2
    print(f"\nNORAD {k}: {len(t)} ring alerts, t = {t.min():.1f}-{t.max():.1f} s, range {rho.min()/1e3:.0f}-{rho.max()/1e3:.0f} km")
    print(f"  offset (mod 90 ms) = {coef2[0]*1e3:.4f} ms, drift = {coef2[1]*1e6:.3f} us/s ({coef2[1]*1e6:.3f} ppm)")
    print(f"  residual after offset+drift: robust sigma = {mad*1e6:.2f} us ({mad*C:.0f} m), rms of inliers = {res2.std()*1e6:.2f} us ({res2.std()*C:.0f} m), outliers = {(~good).sum()}")
    # without range correction, for comparison: does correcting for range actually flatten it?
    raw = np.unwrap(((t) % FRAME) * 2 * np.pi / FRAME) * FRAME / (2 * np.pi)
    c3, *_ = np.linalg.lstsq(A[good], raw[good], rcond=None)
    print(f"  same fit WITHOUT range correction: rms = {(raw[good]-A[good]@c3).std()*1e6:.1f} us  (range-rate signal the model must explain)")
    out.append((k, coef2, res2.std(), good.sum()))
    allt += list(t[good]); allr += list(ph[good]); allk += [k] * good.sum()

# Joint fit: one receiver clock (offset + drift) shared by all satellites, plus a per-satellite constant
ks = sorted(set(allk)); t = np.array(allt); ph = np.array(allr); kk = np.array(allk)
# bring phases to a common branch near satellite 1's offset (90 ms ambiguity is per satellite anyway)
A = np.vstack([t - t.mean()] + [(kk == k).astype(float) for k in ks]).T
coef, *_ = np.linalg.lstsq(A, ph, rcond=None)
res = ph - A @ coef
print(f"\nJOINT (one clock drift for all satellites + per-satellite offset): drift = {coef[0]*1e6:.3f} ppm, rms = {res.std()*1e6:.2f} us ({res.std()*C:.0f} m)")
for k, o in zip(ks, coef[1:]):
    print(f"  per-satellite offset mod 90 ms, NORAD {k}: {o*1e3:.4f} ms")
