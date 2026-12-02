"""Profile spacecraft epoch ambiguity with recorded packets and no site reference.

The zero row is the reference for position changes. None of the three assumed
epoch means is selected as a navigation setting by this diagnostic.
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from broadcast_orbit import CELL_M, basis_and_rate
from stationary_filter import C, DEFAULT_PRIOR, ROOT, LiveReceiver, StationaryFilter, local_scale, xyz
from stationary_inputs import RunInputs
from stationary_pilots import PilotInputs


class DiagnosticFilter(StationaryFilter):
    def __init__(self, catalog, end_s, epoch_s, waveform=False):
        super().__init__(catalog, DEFAULT_PRIOR, channel3=waveform)
        self.x[5] = epoch_s
        if waveform:
            # Conditional identification test at each stated hypothesis. The
            # operational estimator instead infers its epoch and covariance.
            self.P[5, 5] = 0.
        self.window_start = end_s - 600.
        self.arrival_residual_m = []
        self.doppler_residual_hz = []
        self.carrier_hz = 0.
        self.log_scores = []

    def update(self, residual, h, sigma):
        if self.last_rf_s >= self.window_start:
            variance = h @ self.P @ h + sigma*sigma
            self.log_scores.append(-.5*(np.log(2*np.pi*variance) + residual**2/variance))
            if h[2] == 1:
                self.arrival_residual_m.append(abs(residual))
            else:
                self.doppler_residual_hz.append(abs(residual)*self.carrier_hz/C)
        super().update(residual, h, sigma)


def cell_geometry(inputs, events):
    """Build a diagnostic data set of independently decoded satellite positions."""
    paging = inputs.new_clock()
    # The coarse regional prior only estimates light time, a few milliseconds.
    rx = xyz(DEFAULT_PRIOR)
    by_sat = defaultdict(list)
    for event in events:
        if event.kind == 'paging':
            paging.observe(event.phase_s)
        elif paging.bias_s is not None and event.xyz_m is not None:
            p, v, a = inputs.orbits.state(event.sat, event.time_s - paging.bias_s)
            tau = np.linalg.norm(p-rx)/C
            p = p - tau*v + .5*tau**2*a
            v = v - tau*a
            B, _ = basis_and_rate(p, v, a)
            by_sat[event.sat].append((np.asarray(event.xyz_m)-p, B, v))
    # Use populated tracks for the retrospective, three-parameter orbit fits.
    return {sat: tuple(map(np.asarray, zip(*values))) for sat, values in by_sat.items()
            if len(values) >= 15}


def profile_cells(tracks, epoch):
    """Profile the same local RTC offset at each epoch on each satellite."""
    residuals, speeds, projected = [], [], []
    ascending = 0
    descending = 0
    for raw, basis, velocity in tracks.values():
        ascending += bool(np.all(velocity[:, 2] > 0))
        descending += bool(np.all(velocity[:, 2] < 0))
        v_local = np.einsum('nji,nj->ni', basis, velocity)
        speeds.extend(np.linalg.norm(velocity, axis=1))
        projected.extend(np.linalg.norm(v_local-v_local.mean(axis=0), axis=1))
        fit_data = (raw-epoch*velocity).ravel()
        design = basis.reshape(-1, 3)
        start = np.linalg.lstsq(design, fit_data, rcond=None)[0]

        def excess(local):
            error = design @ local - fit_data
            return np.sign(error)*np.maximum(0., abs(error)-CELL_M/2)

        # Robust scale (1% of cell width) is a diagnostic choice. All three
        # epoch hypotheses use the same objective, scale and set of packets.
        fit = least_squares(excess, start, loss='huber', f_scale=.01*CELL_M)
        residuals.extend(abs(design @ fit.x - fit_data))
    return dict(profiled_cell_packets=len(speeds), profiled_satellites=len(tracks),
                ascending_tracks=ascending, descending_tracks=descending,
                rms_epoch_derivative_mps=np.sqrt(np.mean(np.square(speeds))),
                rms_after_free_local_offsets_mps=np.sqrt(np.mean(np.square(projected))),
                p99_abs_profiled_cell_coordinate_residual_m=np.percentile(residuals, 99))


def profile(day, waveform=False):
    inputs = PilotInputs(ROOT, day) if waveform else RunInputs(ROOT, day)
    inputs.full_slot_clock = waveform
    events = list(inputs.events())
    tracks = cell_geometry(inputs, events)
    trials = []
    for epoch in (0., -.1, .1):
        nav = DiagnosticFilter(inputs.orbits, inputs.end_s, epoch, waveform)
        receiver = LiveReceiver(inputs, DEFAULT_PRIOR)
        receiver.nav = nav
        for event in events:
            if event.available_s > np.floor(inputs.end_s):
                break
            nav.carrier_hz = event.carrier_hz
            receiver.receive(event)
        ll = np.array(nav.output(inputs.end_s)[1:3])
        if epoch == 0:
            reference_ll = ll
        dn, de = (ll-reference_ll) * local_scale(reference_ll)
        trials.append(dict(run=day, prior_epoch_ms=epoch*1000,
                           posterior_epoch_ms=nav.x[5]*1000,
                           posterior_epoch_sigma_ms=np.sqrt(nav.P[5, 5])*1000,
                           relative_east_m=de, relative_north_m=dn, relative_horizontal_m=np.hypot(de, dn),
                           median_abs_arrival_innovation_m=np.median(nav.arrival_residual_m),
                           p95_abs_arrival_innovation_m=np.percentile(nav.arrival_residual_m, 95),
                           median_abs_carrier_innovation_hz=np.median(nav.doppler_residual_hz),
                           p95_abs_carrier_innovation_hz=np.percentile(nav.doppler_residual_hz, 95),
                           mean_gaussian_log_score_per_scalar=np.mean(nav.log_scores),
                           rf_and_arrival_scalar_count=len(nav.log_scores),
                           **profile_cells(tracks, epoch)))
    low, high = trials[1], trials[2]
    distance = np.hypot(high['relative_east_m']-low['relative_east_m'],
                        high['relative_north_m']-low['relative_north_m'])
    for trial in trials:
        trial['separation_between_extreme_hypotheses_m'] = distance
    return trials


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--waveform', action='store_true', help='condition the full-slot receiver on each fixed epoch')
    args = parser.parse_args()
    rows = profile('1130', args.waveform) + profile('1129', args.waveform)
    folder = Path(ROOT, 'analysis', 'convergence_results')
    out = (folder/'waveform' if args.waveform else folder) / 'epoch_sensitivity.csv'
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(out)
