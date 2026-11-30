"""Export the 11-25 ring-alert pseudoranges to CSV.

pseudorange_raw_m  = c * (arrival time folded on the 90 ms Iridium frame). It is a pseudorange in the
                     usual sense: true range + c * (receiver clock offset + drift * t), modulo 26,981 km.
clock_corrected_m  = raw minus the clock offset/drift found by the pseudorange-only solve (prsolve.py),
                     with the 90 ms ambiguity resolved. This should equal the geometric range.
range_to_true_m    = range from the orbit file to the TRUE antenna, for checking only (not used above).
"""
import csv, sys, math
import numpy as np
sys.argv = [sys.argv[0], sys.argv[1]]
src = open(__file__.replace('export_pseudoranges.py', 'prsolve.py'), encoding='utf-8').read()
src = src.split("se = ecef(*SEED, H) - O")[0]           # reuse loaders/solver, skip its printed runs
ns = {'__name__': 'lib'}; exec(compile(src, 'prsolve.py', 'exec'), ns)
D, C, FRAME = ns['D'], ns['C'], ns['FRAME']
O, EB, NB, t, ks, tm = ns['O'], ns['EB'], ns['NB'], ns['t'], ns['ks'], ns['tm']
se = ns['ecef'](*ns['SEED'], ns['H']) - O
en = ns['solve']((se @ EB, se @ NB), label='solve used for clock terms')
# recover clock terms at the solved position
x = O + en[0]*EB + en[1]*NB; rho = ns['ranges'](x)
ph = (t - rho/C) % FRAME; A = np.column_stack([np.ones_like(t), t - tm])
b0 = np.median(ph); ph = b0 + ((ph - b0 + FRAME/2) % FRAME) - FRAME/2
(b, d), *_ = np.linalg.lstsq(A, ph, rcond=None)
rho_true = ns['ranges'](O)
NAME = {'43479': 'IRIDIUM 22', '43249': 'IRIDIUM 74', '43480': 'IRIDIUM 7'}
out = sys.argv[1].rstrip('\\/') + '_pseudoranges.csv' if False else 'C:/IridiumPassReplay/analysis/pseudoranges_20261125.csv'
with open(out, 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['time_s', 'norad_id', 'satellite', 'pseudorange_raw_m', 'clock_offset_s', 'clock_drift_ppm',
                'clock_corrected_range_m', 'range_to_true_antenna_m', 'difference_m'])
    for ti, k, rt in zip(t, ks, rho_true):
        raw = C * (ti % FRAME)
        clk = b + d*(ti - tm)
        corr = (ti - clk) % FRAME * C
        # resolve the 26,981 km ambiguity: pick the branch closest to the orbit-predicted range at the solved position
        rp = np.linalg.norm(ns['satpos'](k, ti - 0.006) - x)
        corr += round((rp - corr) / (FRAME*C)) * FRAME * C
        w.writerow([f'{ti:.9f}', k, NAME[k], f'{raw:.1f}', f'{clk:.9f}', f'{d*1e6:.4f}', f'{corr:.1f}', f'{rt:.1f}', f'{corr-rt:.1f}'])
print('wrote', out, len(t), 'rows; clock offset (mod 90 ms) = %.4f ms, drift = %.3f ppm' % (b*1e3, d*1e6))
