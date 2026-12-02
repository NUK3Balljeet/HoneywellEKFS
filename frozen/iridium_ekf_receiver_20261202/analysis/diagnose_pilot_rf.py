"""Test same-burst carrier precision and quality classification without site or orbit truth."""
import argparse
from collections import defaultdict, deque
import csv
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.stationary_pilots import CarrierNoise, PilotInputs, quadratic_contrast


def scatter(values):
    a = np.asarray(values)
    return float(1.4826*np.median(abs(a - np.median(a))))


def local_errors(packets):
    """Local quadratic contrasts, and class weights in their measurement variance.

    A centre frequency is predicted from four adjacent same-satellite samples.
    The normalised contrast cancels any quadratic frequency path, irrespective
    of absolute receiver location, speed, oscillator bias or timing epoch.
    Operational estimation never receives the future samples used for scoring.
    """
    results = []
    for epoch in range(2, len(packets)-2):
        group = packets[epoch-2:epoch+3]
        contrast = quadratic_contrast(group)
        if contrast is not None:
            results.append((*contrast, group[2].has_pilot))
    return np.asarray(results, dtype=float).reshape(-1, 3)


def paired_triplets(packets):
    """Compare identical physical bursts and cadence for both carrier estimators."""
    paired = [p for p in packets if p.has_pilot]
    contrasts = []
    for a,b,c in zip(paired, paired[1:], paired[2:]):
        if c.time_s - a.time_s > 10.:
            continue
        def residual(source, time_field):
            ta,tb,tc = (getattr(p,time_field) for p in (a,b,c))
            f = (tb-ta)/(tc-ta)
            return (getattr(b,source)-(1-f)*getattr(a,source)-f*getattr(c,source))/np.sqrt(1+f*f+(1-f)**2)
        contrasts.append([residual('decoder_hz', 'time_s'), residual('pilot_hz', 'pilot_time_s')])
    return np.array(contrasts).reshape(-1,2)


def loss(data, sigmas):
    r, alpha, _ = data.T
    var = alpha*sigmas[0]**2 + (1-alpha)*sigmas[1]**2
    return float(np.mean((r*r/var + np.log(var))/2))


def forward_scores(events):
    """Freeze each predicted variance before receiving the first of five packets."""
    model = CarrierNoise()
    tracks = {}
    single_sum, single_count = 20.**2, 1
    scores = []
    for e in events:
        if e.kind != 'ira':
            continue
        sigmas = model.sigmas()
        if sigmas[int(e.has_pilot)] != e.rf_sigma_hz:
            raise AssertionError('Packet variance used observations from the current stencil')
        track = tracks.setdefault(e.sat, deque(maxlen=5))
        track.append((e, sigmas**2, single_sum/single_count))
        if len(track)==5:
            contrast = quadratic_contrast([p[0] for p in track])
            if contrast is not None:
                r, a = contrast
                _, v, single = track[0]
                vals = np.array((20.**2, single, v[0]*(1-a)+v[1]*a))
                scores.append((r*r/vals + np.log(vals))/2)
                single_sum += r*r
                single_count += 1
        model.learn(e)
    return np.mean(scores,axis=0)


def diagnostic():
    measurements, result = {}, {}
    for day in ('1130','1129','1125'):
        inputs = PilotInputs(ROOT, day)
        events = list(inputs.events())
        grouped = defaultdict(list)
        for e in events:
            if e.kind == 'ira':
                grouped[e.sat].append(e)
        measurements[day] = np.concatenate([local_errors(p) for p in grouped.values()])
        pairs = np.concatenate([paired_triplets(p) for p in grouped.values()])
        r, _, central = measurements[day].T
        fixed, learned, classified = forward_scores(events)
        result[day] = dict(run=day, available_matches=sum(e.has_pilot for group in grouped.values() for e in group),
                           paired_triples=len(pairs), decoder_pair_mad_hz=scatter(pairs[:,0]),
                           pilot_pair_mad_hz=scatter(pairs[:,1]), comparable_five_packet_windows=len(r),
                           coherent_centre_rms_hz=np.mean(r[central==1]**2)**.5,
                           unconfirmed_centre_rms_hz=np.mean(r[central==0]**2)**.5,
                           forward_fixed20_nll=fixed,forward_single_nll=learned,forward_flagged_nll=classified)
    for day in result:
        train = np.concatenate([x for label,x in measurements.items() if label!=day])
        test = measurements[day]
        fixed = np.sqrt(np.mean(train[:,0]**2))
        fit = minimize(lambda z:loss(train,np.exp(z)), np.log((fixed,fixed)),method='L-BFGS-B')
        if not fit.success:
            raise RuntimeError(fit.message)
        sig = np.exp(fit.x)
        result[day].update(heldout_constant_sigma_hz=fixed,
                           trained_pilot_present_sigma_hz=sig[0],trained_pilot_absent_sigma_hz=sig[1],
                           heldout_single_nll=loss(test,(fixed,fixed)),heldout_deconvolved_nll=loss(test,sig),
                           heldout_conditional_rms_nll=loss(test,tuple(np.mean(train[train[:,2]==k,0]**2)**.5
                                                                       for k in (1,0))))
    return list(result.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'analysis'/'convergence_results'/'pilot_rf_diagnostic.csv')
    args = parser.parse_args()
    rows = diagnostic()
    with args.output.open('w',newline='',encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(row)
