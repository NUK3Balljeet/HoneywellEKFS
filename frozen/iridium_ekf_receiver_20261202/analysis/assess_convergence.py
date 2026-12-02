"""Independent scoring, stress replay and synthetic trials for the stationary filter.

Run from any directory. Only this assessment and the existing judge use the
reference positions. The estimator does not import this module.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter_ns

# Keep independently spawned trials from creating a full BLAS thread pool each.
for variable in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
    os.environ[variable] = '1'

import numpy as np
from sgp4 import omm
from sgp4.api import Satrec

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import score_filter as judge
from stationary_inputs import RunInputs
from stationary_filter import replay

from clock_solution.clock import A, C, E2, ERA, PERIOD, Orbit, geometry, local_scale, read_rows, wrap, xyz

FIELDS = ['time_s', 'lat_deg', 'lon_deg', 'sigma_e_m', 'sigma_n_m', 'cov_en_m2']
DEFAULT_DIR = ROOT / 'analysis' / 'convergence_results'
SEED = 20261202


def write_csv(path, rows):
    rows = list(rows)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def errors(rows, ref):
    east, north = judge.en(rows[:, 1], rows[:, 2], ref)
    se, sn, cen = rows[:, 3:].T
    det = se**2 * sn**2 - cen**2
    if np.any(det <= 0) or np.any(se <= 0) or np.any(sn <= 0):
        raise ValueError('Output covariance must be positive definite')
    squared = (east**2 * sn**2 - 2 * cen * east * north + north**2 * se**2) / det
    return np.hypot(east, north), squared


def summarize(rows, ref, start, end):
    rows = np.asarray(rows, dtype=float)
    if not np.isfinite(rows).all() or np.any(np.diff(rows[:, 0]) <= 0):
        raise ValueError('Output must be finite and strictly increasing')
    h, m2 = errors(rows, ref)
    t = rows[:, 0]
    usable = (t >= start) & (t <= end)
    t, h, m2 = t[usable], h[usable], m2[usable]
    win = t >= end - judge.WINDOW_S
    expected = np.arange(np.ceil(max(start, end - judge.WINDOW_S)), np.floor(end) + 1)
    if not np.array_equal(t[win], expected):
        raise ValueError('Missing or additional output in the integer-Hz scoring grid')
    def permanence(limit):
        outside = np.flatnonzero(h >= limit)
        idx = int(outside[-1] + 1) if outside.size else 0
        return float(t[idx]) if idx < len(t) else None
    return dict(window_n=int(win.sum()), final_m=float(h[-1]), max_m=float(h[win].max()),
                median_m=float(np.median(h[win])), ellipse_fraction=float((m2[win] <= judge.CHI2_2D_95).mean()),
                final_inside=bool(m2[-1] <= judge.CHI2_2D_95), under500_all=bool(np.all(h[win] < 500)),
                under200_all=bool(np.all(h[win] < 200)), stays500_capture_s=permanence(500),
                stays200_capture_s=permanence(200))


def end_and_ref(day):
    folder, ref, _ = judge.RUNS[day]
    return judge.run_end(ROOT / folder), ref


def clock_carrier_closure(events):
    """Descriptive sensor agreement with no receiver position or orbit input.

    If one crystal drives sampling and tuning, the change of arrival phase
    plus the integrated apparent fractional Doppler should be linear. Fit its
    slope without a prior. These retrospective slopes never enter replay.
    """
    from scipy.integrate import cumulative_trapezoid
    from scipy.stats import theilslopes
    tracks = {}
    for e in events:
        if e.kind == 'ira':
            tracks.setdefault(e.sat, []).append(e)
    summary = {}
    for sat, samples in tracks.items():
        t = np.array([e.time_s for e in samples])
        y = np.array([e.hz/e.carrier_hz for e in samples])
        # Analysis-only descriptive selection: longest densely sampled arc,
        # avoiding quadrature across gaps. Retain arcs at least a minute long.
        arc = max(np.split(np.arange(len(t)), 1+np.flatnonzero(np.diff(t)>20.)), key=len)
        t, y = t[arc], y[arc]
        if len(arc) < 2 or t[-1]-t[0] < 60.:
            continue
        t = t-t[0]
        closure = wrap(t, .09) + cumulative_trapezoid(y,t,initial=0)
        slope, intercept, *_ = theilslopes(closure,t)
        centered = closure - slope*t - intercept
        summary[sat] = dict(events=len(arc), span_s=float(t[-1]),
                            slope_hz=float(slope*samples[0].carrier_hz),
                            residual_iqr_us=float(1e6*np.ptp(np.quantile(centered,[.25,.75]))))
    return summary


def plot_roof(folder):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.7), sharex=True, layout='constrained')
    for day, ax in zip(('1130', '1129'), axes):
        end, ref = end_and_ref(day)
        rows = np.asarray(judge.load(folder / f'{day}.csv', live=False))
        h, m2 = errors(rows, ref)
        # Radius at which the ray from estimate to reference intersects the
        # two-standard-deviation ellipse. Handles tilted E/N covariance.
        radius = np.divide(2*h, np.sqrt(m2), out=np.full_like(h, np.nan), where=m2>0)
        t = rows[:, 0] / 60
        ax.axvspan((end-600)/60, end/60, color='#ded9cb', alpha=.46, label='Scoring window')
        ax.plot(t, h, color='#13687a', lw=1.7, label='Horizontal error')
        ax.plot(t, radius, color='#b2662b', lw=1.2, label='2σ radius along error direction')
        ax.axhline(500, color='#513d44', ls='--', lw=1, label='500 m requirement')
        ax.set_yscale('log')
        ax.set_ylim(max(1., min(h.min(),np.nanmin(radius))*.75), max(h.max(),np.nanmax(radius))*1.2)
        ax.set_ylabel('Distance (m)')
        ax.set_title(f'November {day[-2:]}', loc='left', fontsize=11, weight='bold')
        ax.grid(axis='y', alpha=.18)
        ax.spines[['top', 'right']].set_visible(False)
    axes[0].legend(loc='best', ncols=2, fontsize=8)
    axes[-1].set_xlabel('Minutes from capture start')
    fig.savefig(folder / 'roof_error.png', dpi=160)
    plt.close(fig)


def load_inputs(day, channel3=False, root=ROOT, **kwargs):
    if channel3 == 'messaging':
        from analysis.stationary_messaging import MessagingInputs
        return MessagingInputs(root, day, **kwargs)
    if channel3 == 'waveform':
        from analysis.stationary_pilots import PilotInputs
        inputs = PilotInputs(root, day, **kwargs)
        inputs.full_slot_clock = True
        return inputs
    if channel3:
        from analysis.stationary_tones import AugmentedInputs
        return AugmentedInputs(root, day, **kwargs)
    return RunInputs(root, day, **kwargs)


def timed_replay(inputs, integrity=False, ordered=False):
    seen, front_ms = [], []
    raw = iter(inputs.events())
    def measured():
        while True:
            start = perf_counter_ns()
            e = next(raw, None)
            if e is None:
                return
            front_ms.append((perf_counter_ns()-start)/1e6)
            seen.append(e)
            yield e
    start = perf_counter_ns()
    rows, metrics = replay(inputs, events=measured(), integrity=integrity, ordered=ordered)
    elapsed = (perf_counter_ns()-start)/1e6
    metrics.update(frontend_yield_median_ms=float(np.median(front_ms)),
                   frontend_yield_p99_ms=float(np.percentile(front_ms,99)),
                   frontend_yield_max_ms=max(front_ms),
                   frontend_plus_update_upper_bound_ms=max(front_ms)+metrics['update_max_ms'],
                   replay_wall_ms=elapsed)
    return rows, metrics, seen


def physical_prefix(day, inputs, cutoff, channel3, integrity=False, ordered=False):
    """Repeat acquisition and association with a physically truncated archive."""
    with tempfile.TemporaryDirectory(prefix='iridium-prefix-') as work:
        root = Path(work)
        target = root/'runs'/inputs.folder.name
        target.mkdir(parents=True)
        shutil.copytree(ROOT/'tle', root/'tle')
        shutil.copy2(inputs.folder/'capture.utc_model.json', target)
        # Keep the original capture metadata so an unfinished block at the cut
        # cannot be made artificially available by changing its recorded end.
        names = ['all_demodulated_frames.csv', 'decoded_ims_review.csv',
                 'decoded_ira_review.csv', 'ira_seed_events.csv', 'capture.blocks.csv']
        if channel3:
            names.append('channel3_measurements.csv')
        for name in names:
            with (inputs.folder/name).open(encoding='utf-8-sig',newline='') as src, \
                 (target/name).open('w',encoding='utf-8',newline='') as dst:
                reader = csv.DictReader(src)
                writer = csv.DictWriter(dst, fieldnames=reader.fieldnames)
                writer.writeheader()
                for row in reader:
                    if name == 'capture.blocks.csv':
                        time = (int(row['first_sample_index'])+int(row['num_samples'])) / inputs.rate
                    else:
                        time = float(row['time_s'])
                    if time <= cutoff:
                        writer.writerow(row)
        short = load_inputs(day, channel3, root=root)
        short.end_s = cutoff
        return replay(short, integrity=integrity, ordered=ordered)[0]


def main_real(folder, channel3=False, integrity=False, ordered=False):
    result, official = {}, []
    for day in ('1130', '1129', '1125'):
        inputs = load_inputs(day, channel3)
        rows, metrics, seen = timed_replay(inputs, integrity, ordered)
        rows = np.asarray(rows, dtype=float)
        path = folder / f'{day}.csv'
        write_csv(path, (dict(zip(FIELDS, row)) for row in rows))
        cmd = [sys.executable, str(ROOT / 'analysis' / 'score_filter.py'), day, str(path)]
        judged = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)
        official.append(f'{day}\n{judged.stdout}')
        end, ref = end_and_ref(day)
        result[day] = summarize(rows, ref, inputs.start_s, end)
        if channel3 and not integrity:
            no_tones, _ = replay(inputs, events=(e for e in seen if e.kind != 'tone'), ordered=ordered)
            result[day]['same_model_without_channel3'] = summarize(no_tones, ref, inputs.start_s, end)
            result[day]['event_counts'] = dict(Counter(e.kind for e in seen))
            primary_rows, _ = replay(RunInputs(ROOT, day))
            archived = np.asarray(judge.load(DEFAULT_DIR/f'{day}.csv', False))
            result[day]['primary_csv_identical'] = np.array_equal(primary_rows, archived)
            if not result[day]['primary_csv_identical']:
                raise AssertionError(f'{day}: default path differs from frozen primary')
        if channel3 == 'messaging' and not integrity:
            no_message, _ = replay(inputs, events=(e for e in seen if e.kind != 'message'), ordered=ordered)
            result[day]['same_model_without_messaging'] = summarize(no_message,ref,inputs.start_s,end)
        if channel3 == 'waveform' and not integrity:
            no_refinement = load_inputs(day, 'waveform')
            no_refinement.full_slot_clock = False
            no_slot, _ = replay(no_refinement, events=iter(seen), ordered=ordered)
            constant_noise = (replace(e, rf_sigma_hz=20.) if hasattr(e,'rf_sigma_hz') else e for e in seen)
            fixed_rf, _ = replay(inputs, events=constant_noise, ordered=ordered)
            result[day]['without_full_slot_clock'] = summarize(no_slot, ref, inputs.start_s, end)
            result[day]['without_pilot_noise_weights'] = summarize(fixed_rf, ref, inputs.start_s, end)
            previous, _ = replay(load_inputs(day, 'channel3'))
            stored = np.asarray(judge.load(DEFAULT_DIR/'channel3'/f'{day}.csv', False))
            result[day]['channel3_csv_identical'] = np.array_equal(stored, previous)
            if not result[day]['channel3_csv_identical']:
                raise AssertionError(f'{day}: Channel 3 path differs from frozen output')
        result[day]['clock_carrier_closure'] = clock_carrier_closure(seen)
        result[day]['timing'] = {k: v for k,v in metrics.items() if 'ms' in k or 'count' in k or 'saturat' in k}
        result[day]['event_counts'] = dict(Counter(e.kind for e in seen))
        if integrity:
            plain, _ = replay(inputs, events=iter(seen), ordered=ordered)
            result[day]['fixed_model_no_integrity'] = summarize(plain, ref, inputs.start_s, end)
            result[day]['mean_path_identical_without_integrity'] = np.array_equal(rows[:,:3],plain[:,:3])
        at = result[day]['stays500_capture_s']
        if at is not None:
            repeats = Counter(e.sat for e in seen if e.kind != 'paging' and e.available_s <= at)
            result[day]['sats_seen_at_500'] = sorted(repeats)
            result[day]['sats_repeated_at_500'] = sorted(k for k,n in repeats.items() if n >= 2)
            # Each spacecraft describes a single visible pass in this short
            # capture unless it recurs after more than half its 100.4-min orbit.
            result[day]['observed_passes_at_500'] = int(sum(1 + np.count_nonzero(np.diff(
                sorted(e.time_s for e in seen if e.kind!='paging' and e.sat==sat and e.available_s<=at)) > 100.4*30)
                for sat in repeats))
        # An independent replay with the tail physically removed must return
        # exactly identical historical estimates, including their covariance.
        cut = np.floor((inputs.start_s + end)/2)
        prefix_rows = physical_prefix(day, inputs, cut, channel3, integrity, ordered)
        original_prefix = rows[rows[:, 0] <= cut]
        result[day]['identical_prefix'] = np.array_equal(original_prefix, prefix_rows)
        result[day]['prefix_rows'] = len(original_prefix)
        if not result[day]['identical_prefix']:
            raise AssertionError(f'{day}: future-event removal changed prefix')
        print(f'{day} {result[day]["max_m"]:.1f} m worst in window', flush=True)
    (folder / 'official_scores.txt').write_text('\n'.join(official), encoding='utf-8')
    plot_roof(folder)
    return result


def stress_case(case):
    name, sat, start, prior, channel3, integrity, ordered = case
    inputs = load_inputs('1130', channel3, start_s=start, exclude=sat)
    events = list(inputs.events())
    if sat is not None and any(e.sat == sat for e in events if e.kind != 'paging'):
        raise AssertionError(f'{sat}: retained a held-out spacecraft')
    if name.startswith('omit_clock_'):
        events = anonymous_clock_mask(inputs, events, sat)
    opts = {'prior':prior} if prior is not None else {}
    if integrity:
        opts['integrity'] = True
    if ordered:
        opts['ordered'] = True
    rows, metrics = replay(inputs, events=iter(events), **opts)
    end, ref = end_and_ref('1130')
    return dict(case=name, excluded_norad=sat, start_s=start, paging_used=sum(e.kind=='paging' for e in events),
                update_max_ms=metrics['update_max_ms'],
                **summarize(rows, ref, inputs.start_s, end))


def anonymous_clock_mask(inputs, events, omitted):
    """Drop anonymous paging whenever the excluded satellite might be visible.

    Additional conservative stress experiment. The scoring fixture assumes
    the receiver lies within 100 km of the rounded regional prior (five times
    the challenge's example 20 km prior). Bound the change in receiver position
    and local upward direction across that region. A further 2 km is an explicit
    stress-test margin for the challenge's ±1 km along-track error and the
    sub-slot difference between transmit/receive instants. The co-slot pair is
    tested together. Unknown operational orbit errors can exceed this model.
    """
    center = (45., -93.)
    rx = xyz(center)
    lat, lon = np.radians(center)
    up = np.array([np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)])
    region = 100_000.
    radius_lower = A*(1-E2)  # smallest meridional curvature radius
    targets = {41921,43570} if omitted in {41921,43570} else {omitted}
    delay = inputs.new_clock().delay_midpoint_s
    filtered = []
    for event in events:
        if event.kind == 'paging':
            estimated_epoch = event.time_s - (event.phase_s - delay)
            for k in targets & inputs.orbits.satellites.keys():
                line = inputs.orbits.state(k, estimated_epoch)[0] - rx
                margin = region + np.linalg.norm(line)*region/radius_lower + 2_000.
                if line @ up >= -margin:
                    break
            else:
                filtered.append(event)
        else:
            filtered.append(event)
    return filtered


def pooled(worker, jobs, workers):
    if workers == 1:
        return list(map(worker, jobs))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(worker, jobs))


def stress(folder, workers, channel3=False, integrity=False, ordered=False):
    inputs = load_inputs('1130', channel3)
    sats = sorted({e.sat for e in inputs.events() if e.kind != 'paging'})
    jobs = [(f'omit_{s}', s, 0., None) for s in sats]
    jobs.extend((f'omit_clock_{s}', s, 0., None) for s in sats)
    jobs.extend((f'start_{t}s', None, float(t), None) for t in (300, 600))
    for direction, degrees in zip(('N','NE','E','SE','S','SW','W','NW'), range(0,360,45)):
        dn_de = 20000 * np.array([np.cos(np.radians(degrees)),np.sin(np.radians(degrees))])
        prior = np.array(judge.ROOF) + dn_de / local_scale(judge.ROOF)
        jobs.append((f'20km_{direction}', None, 0., tuple(prior)))
    rows = pooled(stress_case, [(*job, channel3, integrity, ordered) for job in jobs], workers)
    write_csv(folder/'stress.csv', rows)
    return rows


class Simulator:
    """Use recorded event types, IDs, scheduling slots and decode latencies.

    Generate fresh RF, paging, burst arrivals and coarse spacecraft reports.
    Simulation-only SGP4 splines may use the whole schedule; operational
    replay has its own independent orbit provider and sees only its events.
    """

    def __init__(self):
        self.inputs = RunInputs(ROOT, '1130')
        events = list(self.inputs.events())
        self.ira = [e for e in events if e.kind == 'ira']
        self.paging = [e for e in events if e.kind == 'paging']
        self.ids = np.array([e.sat for e in self.ira])
        self.unique = np.unique(self.ids)
        self.carriers = np.array([e.carrier_hz for e in self.ira])
        self.ref = np.array(judge.ROOF)
        self.rx = xyz(self.ref)
        self.elements = {int(r['NORAD_CAT_ID']): r for r in read_rows(ROOT/'tle'/'tle11_30_26.csv')}
        self.ira_times = np.array([e.time_s for e in self.ira])
        self.paging_times = np.array([e.time_s for e in self.paging])
        self.phases = np.array([e.phase_s for e in self.paging])
        self.frame_epoch = wrap(self.inputs.zero_utc - ERA, .09)
        self.end, _ = end_and_ref('1130')

    def true_paths(self, offsets_m):
        paths = {}
        for sat, offset in zip(self.unique, offsets_m):
            fields = self.elements[sat].copy()
            rec = Satrec()
            omm.initialize(rec, fields)
            # Move the true satellite along its orbit by changing mean anomaly
            # at epoch; keep the OMM delivered to the replay untouched. For
            # these near-circular orbits the arc displacement is a*delta_M.
            radius_m = rec.a * rec.radiusearthkm * 1000.
            fields['MEAN_ANOMALY'] = str(float(fields['MEAN_ANOMALY']) + np.degrees(offset/radius_m))
            omm.initialize(rec, fields)
            paths[sat] = Orbit(rec, self.inputs.zero_utc, self.inputs.end_s)
        return paths

    def simulate(self, seed, orbit_bound, doppler_only):
        rng = np.random.default_rng(seed)
        offsets = rng.uniform(-1., 1., len(self.unique)) * orbit_bound
        paths = self.true_paths(offsets)
        rf_offsets = rng.normal(0., 500., len(self.unique))
        slot_delays = rng.uniform(0., .02032, len(self.unique))
        # Random clock epoch inside the unambiguous paging cycle. These draws
        # vary phase; they do not grant a clock correction to the estimator.
        clock_offset = rng.uniform(-.7, .7)
        carrier = np.median(self.carriers)

        def receiver_stamp(t):
            # A measured RF frequency ramp +300 Hz corresponds to a crystal
            # slowing by 300/f. Its integral also warps the sample timestamps.
            early = np.clip(t, 0., 480.)
            integrated_hz = .5*(300./480.)*early**2 + 300.*np.maximum(0., t-480.)
            return t + clock_offset - integrated_hz/carrier

        # Drop the recorded fractional receive phase. Original range, RF,
        # paging bias and broadcast coordinates cannot leak into the trial.
        tx = self.ira_times - wrap(self.frame_epoch + self.ira_times, .09)
        true_rx = tx.copy()
        for _ in range(3):
            rho, _ = geometry(paths, true_rx, self.ids, self.ref)
            true_rx = tx + rho/C
        _, rate = geometry(paths, true_rx, self.ids, self.ref)
        times = receiver_stamp(true_rx) + rng.normal(0., 2e-6, len(tx))
        ramp = 300. * np.clip(true_rx / 480., 0., 1.)
        ix = np.searchsorted(self.unique, self.ids)
        hz = -self.carriers/C * rate + rf_offsets[ix] + ramp + rng.normal(0., 20., len(tx))
        spacecraft = np.empty((len(tx), 3))
        for k in self.unique:
            select = self.ids == k
            spacecraft[select] = 4000.*np.rint(paths[k].path(tx[select])/4000.)
        out = []
        for i, e in enumerate(self.ira):
            xyz_m = None if doppler_only or e.xyz_m is None else tuple(spacecraft[i])
            out.append(replace(e, time_s=times[i], available_s=times[i]+(e.available_s-e.time_s),
                               hz=hz[i], xyz_m=xyz_m, timing=not doppler_only))

        # Reuse decoded paging labels, regenerate IMS propagation and marker
        # delay (uniform within the simplex slot, as in evaluate.py).
        ptx = self.paging_times - self.phases
        distance = np.stack([np.linalg.norm(paths[k].path(ptx)-self.rx, axis=1) for k in self.unique])
        near = np.argmin(distance, axis=0)
        arrival = receiver_stamp(ptx + distance.min(axis=0)/C + slot_delays[near])
        arrival += rng.normal(0., 2e-6, len(ptx))
        phase = wrap(self.phases + (arrival - self.paging_times), PERIOD)
        for i, e in enumerate(self.paging):
            out.append(replace(e, time_s=arrival[i], available_s=arrival[i]+(e.available_s-e.time_s),
                               phase_s=phase[i]))
        return sorted((e for e in out if e.time_s >= self.inputs.start_s), key=lambda e:e.available_s)


_SIM = None


def trial(job):
    global _SIM
    if _SIM is None:
        _SIM = Simulator()
    seed, orbit_bound, doppler_only, channel3_state = job
    events = _SIM.simulate(seed, orbit_bound, doppler_only)
    # Evaluate the augmented model with the same reproducible IRA/paging input
    # schedule. No synthetic generator of independently identified C3 UWs is
    # available. This experiment measures only the changed state/prior behavior.
    _SIM.inputs.channel3 = channel3_state
    rows, _ = replay(_SIM.inputs, events=iter(events))
    return dict(seed=seed, orbit_bound_m=orbit_bound, observables='doppler_paging' if doppler_only else 'all',
                **summarize(rows, _SIM.ref, _SIM.inputs.start_s, _SIM.end))


def synthetic(folder, workers, draws, channel3_state=False):
    # Pair the two observable sets on identical draws. Use the first of the
    # preregistered seeds for the no-orbit-error case (one requested trial).
    jobs = [(SEED, 0, d) for d in (False, True)]
    jobs.extend((SEED + i, 1000, d) for i in range(draws) for d in (False, True))
    rows = pooled(trial, [(*job,channel3_state) for job in jobs], workers)
    write_csv(folder/'synthetic_draws.csv', rows)
    table = []
    for bound in (0, 1000):
        for obs in ('all', 'doppler_paging'):
            group = [r for r in rows if r['orbit_bound_m']==bound and r['observables']==obs]
            table.append(dict(orbit_bound_m=bound, observables=obs, n=len(group),
                              channel3_state=channel3_state, synthetic_channel3_events=0,
                              draws_under500=sum(r['under500_all'] for r in group),
                              draws_under200=sum(r['under200_all'] for r in group),
                              final_ellipse_covered=sum(r['final_inside'] for r in group),
                              mean_window_ellipse_fraction=np.mean([r['ellipse_fraction'] for r in group]),
                              median_peak_m=float(np.median([r['max_m'] for r in group])),
                              worst_peak_m=max(r['max_m'] for r in group)))
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=('all', 'real', 'stress', 'synthetic'))
    parser.add_argument('--out', type=Path, help='Output directory (default depends on sensor set)')
    sensors = parser.add_mutually_exclusive_group()
    sensors.add_argument('--channel3', action='store_true', help='Evaluate the optional decoded Channel 3 frontend')
    sensors.add_argument('--waveform', action='store_true', help='Evaluate full-slot UTC and learned RF noise')
    sensors.add_argument('--messaging', action='store_true', help='Also evaluate identified Channel 11 acquisition bursts')
    parser.add_argument('--integrity', action='store_true', help='Enable the live integrity covariance estimate')
    parser.add_argument('--ordered', action='store_true', help='Assimilate delayed observations in a bounded lag')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--draws', type=int, default=50)
    args = parser.parse_args()
    if args.workers < 1 or args.draws < 1:
        parser.error('workers and draws must be positive')
    mode = 'messaging' if args.messaging else 'waveform' if args.waveform else 'channel3' if args.channel3 else None
    if args.integrity and mode not in ('waveform','messaging'):
        parser.error('--integrity requires --waveform or --messaging')
    if args.messaging and args.suite=='synthetic':
        parser.error('This generator has no fresh Channel 11 RF stream')
    subdir = f'{mode}_integrity' if args.integrity else mode
    if args.ordered:
        if not mode:
            parser.error('--ordered needs a sensor mode for a separate output directory')
        subdir += '_ordered'
    default = DEFAULT_DIR/subdir if subdir else DEFAULT_DIR
    folder = (args.out or default).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    suites = ('real', 'stress', 'synthetic') if args.suite == 'all' else (args.suite,)
    if args.messaging:
        suites = tuple(k for k in suites if k != 'synthetic')
    path = folder / 'assessment.json'
    results = json.loads(path.read_text()) if path.exists() else {}
    results['sha256'] = model_hashes(mode, args.integrity, args.ordered)
    for suite in suites:
        if suite == 'real':
            results[suite] = main_real(folder, mode, args.integrity, args.ordered)
        elif suite == 'stress':
            results[suite] = stress(folder, args.workers, mode, args.integrity, args.ordered)
        elif args.waveform:
            cmd=[sys.executable, str(ROOT/'analysis'/'simulate_channels.py'),
                 '--workers',str(args.workers),'--draws',str(args.draws),'--out',str(folder)]
            if args.integrity:
                cmd.append('--integrity')
            if args.ordered:
                cmd.append('--ordered')
            subprocess.run(cmd,check=True)
            results[suite] = json.loads((folder/'waveform_summary.json').read_text())
        else:
            results[suite] = synthetic(folder, args.workers, args.draws, args.channel3)
        path.write_text(json.dumps(results, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        print(f'{suite} complete: {path}', flush=True)


def model_hashes(channel3=False, integrity=False, ordered=False):
    names = ['stationary_filter.py', 'stationary_inputs.py', 'broadcast_orbit.py']
    if channel3:
        names.append('stationary_tones.py')
    if channel3 in ('waveform','messaging'):
        names.extend(('stationary_pilots.py','slot_clock.py','simulate_channels.py'))
    if channel3 == 'messaging':
        names.append('stationary_messaging.py')
    if integrity:
        names.extend(p.name for p in (ROOT/'analysis').glob('*integrity*.py'))
    if ordered:
        names.append('ordered_receiver.py')
    return {name: hashlib.sha256((ROOT/'analysis'/name).read_bytes()).hexdigest() for name in names}


if __name__ == '__main__':
    main()
