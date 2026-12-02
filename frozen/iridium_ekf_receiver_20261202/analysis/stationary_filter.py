"""Causal stationary navigation with a shared sample/LO crystal and decoded orbit cells."""

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from time import perf_counter_ns

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from analysis.broadcast_orbit import basis_and_rate, update_cells
from analysis.stationary_inputs import RunInputs
from analysis.slot_clock import SlotClock
from analysis.satellite_integrity import SatelliteIntegrity
from analysis.ordered_receiver import LaggedReceiver
from clock_solution.clock import C, OMEGA, local_scale, wrap, xyz


# Regional starting information allowed in challenge sections 2 and 6.
DEFAULT_PRIOR = (45., -93.)
PRIOR_SIGMA_M = 20_000.
RF_SIGMA_HZ = 20.                 # Challenge section 7.2
ARRIVAL_SIGMA_M = C * 2e-6         # clock_solution/evaluate.py synthetic_data
CELL_EPOCH_SIGMA_S = .02032 / math.sqrt(12.)  # provisional, one simplex slot
ORBIT_SIGMA_M = 1000. / math.sqrt(3.)  # uniform +/-1 km along track, section 7.2
TX_SIGMA_HZ = 500.                 # section 7.2, independently for each spacecraft
FRAME_M = C * .09
# Common PSDs in 11-25/11-30 navigation_oscillator_profile.ini. Use no
# oscillator estimates or calibration data. The archived PSDs are provisional.
FREQ_PSD = C**2 * 3.1773129388971288e-19
DRIFT_PSD = C**2 * 4.488073817207852e-22
FIELDS = ('time_s', 'lat_deg', 'lon_deg', 'sigma_e_m', 'sigma_n_m', 'cov_en_m2')


class StationaryFilter:
    """One joint covariance over receiver, oscillator, and encountered spacecraft."""

    def __init__(self, catalog, prior, *, channel3=False):
        self.catalog = catalog
        self.ref = np.asarray(prior, dtype=float)
        self.scale = local_scale(self.ref)
        # E, N, frame phase [m], crystal rate [m/s], drift [m/s²],
        # common spacecraft payload epoch relative to RF emission [s].
        self.x = np.zeros(6)
        self.P = np.diag(np.square((PRIOR_SIGMA_M, PRIOR_SIGMA_M, FRAME_M,
                                    C*3e-6, C*1e-9, CELL_EPOCH_SIGMA_S)))
        self.channel3_bias = {}
        self.channel3_marker = None
        self.message_bias = {}
        self.message_marker = None
        if channel3:
            # The broadcast position's reference epoch and UW marker latency
            # are different physical quantities. Section III.B of
            # doi:10.1109/TAES.2024.3432645 discusses a ~0.1 s epoch scale.
            # Zero-centred uniform-equivalent prior; no fitted epoch from a site.
            self.P[5, 5] = .1**2 / 3.
            self.channel3_marker = self.add_scalar(ARRIVAL_SIGMA_M)
        self.sats = {}
        self.last_rf_s = None
        self.late_count = 0
        self.outlier_count = 0

    def add_scalar(self, sigma):
        index = len(self.x)
        self.x = np.pad(self.x, (0, 1))
        self.P = np.pad(self.P, ((0, 1), (0, 1)))
        self.P[index, index] = sigma*sigma
        return index

    def satellite(self, sat, carrier):
        if sat not in self.sats:
            # Fixed upper bound is the number of active satellite slots in the
            # input OMM catalog. No dependence on pass count or capture length.
            if sat not in self.catalog.satellites:
                raise ValueError(f'Uncatalogued satellite {sat}')
            base = len(self.x)
            self.sats[sat] = base
            self.x = np.pad(self.x, (0, 5))
            self.P = np.pad(self.P, ((0, 5), (0, 5)))
            # Local orbit [radial, transverse, cross]; RF offset in range-rate
            # units; transmitter-specific marker delay in metres. Cross/radial
            # scales and marker delay lack independent calibrations. Use the
            # challenge orbit scale on each axis and one marker jitter RMS as
            # the provisional delay prior. These are model assumptions.
            self.P[base:, base:] = np.diag(np.square(
                (ORBIT_SIGMA_M, ORBIT_SIGMA_M, ORBIT_SIGMA_M,
                 C*TX_SIGMA_HZ/carrier, ARRIVAL_SIGMA_M)))
        return self.sats[sat]

    def advance(self, t):
        if self.last_rf_s is not None:
            d = t - self.last_rf_s
            if d < 0:
                self.late_count += 1
                return False
            # Exact integral for white rate and drift driving noise. Only
            # these three rows change. Static-position covariance holds in gaps.
            f = np.array(((1., d, d*d/2), (0., 1., d), (0., 0., 1.)))
            q_rate = np.array(((d**3/3, d*d/2, 0), (d*d/2, d, 0), (0, 0, 0)))
            q_drift = np.array(((d**5/20, d**4/8, d**3/6),
                                (d**4/8, d**3/3, d*d/2), (d**3/6, d*d/2, d)))
            self.x[2:5] = f @ self.x[2:5]
            self.P[2:5, :] = f @ self.P[2:5, :]
            self.P[:, 2:5] = self.P[:, 2:5] @ f.T
            self.P[2:5, 2:5] += FREQ_PSD*q_rate + DRIFT_PSD*q_drift
        self.last_rf_s = t
        return True

    def receiver(self):
        ll = self.ref + self.x[[1, 0]] / self.scale
        lat, lon = np.radians(ll)
        east = np.array((-math.sin(lon), math.cos(lon), 0.))
        north = np.array((-math.sin(lat)*math.cos(lon), -math.sin(lat)*math.sin(lon), math.cos(lat)))
        ratio = local_scale(ll) / self.scale
        return xyz(ll), np.column_stack((east*ratio[1], north*ratio[0]))

    def update(self, residual, h, sigma):
        ph = self.P @ h
        predicted_var = max(float(h @ ph), 0.)
        var = predicted_var + sigma*sigma
        # Five-sigma gross-error rejection, using the full prior predictive
        # variance so a previously unheard transmitter starts with its own prior.
        if abs(residual) > 5*math.sqrt(var):
            self.outlier_count += 1
            return
        self.x += (residual/var)*ph
        self.P -= np.outer(ph, ph)/var

    def observe(self, event, clock_bias):
        if not self.advance(event.time_s):
            return
        base = self.satellite(event.sat, event.carrier_hz)
        orb = slice(base, base+3)
        rf_index = base+3
        is_tone = event.kind == 'tone'
        marker_index = None
        if is_tone:
            if self.channel3_marker is None:
                raise ValueError('Channel 3 packet supplied to an IRA-only filter')
            if event.sat not in self.channel3_bias:
                self.channel3_bias[event.sat] = self.add_scalar(C*TX_SIGMA_HZ/event.carrier_hz)
            rf_index = self.channel3_bias[event.sat]
            marker_index = self.channel3_marker
        elif event.kind == 'message':
            if self.message_marker is None:
                self.message_marker = self.add_scalar(ARRIVAL_SIGMA_M)
            if event.sat not in self.message_bias:
                self.message_bias[event.sat] = self.add_scalar(C*TX_SIGMA_HZ/event.carrier_hz)
            rf_index = self.message_bias[event.sat]
            marker_index = self.message_marker
        rx, _ = self.receiver()
        t = event.time_s - clock_bias
        p0, v0, a = self.catalog.state(event.sat, t)
        tau = np.linalg.norm(p0-rx)/C
        # Taylor over light time (<10 ms here); derive orbit velocities from
        # the same rotating correction field as positions.
        p = p0 - tau*v0 + .5*tau**2*a
        v = v0 - tau*a
        B, Bdot = basis_and_rate(p, v, a)
        if event.xyz_m is not None:
            self.x, self.P = update_cells(
                self.x, self.P, orb, B, np.asarray(event.xyz_m)-p,
                epoch_index=5, velocity_mps=v)

        # B and Bdot rotate to the receive-time ECEF axes. In the geometry
        # Jacobians the sub-light-speed implicit time terms are O(v/c).
        angle = OMEGA*tau
        co, si = math.cos(angle), math.sin(angle)
        spin = np.array(((co, si, 0.), (-si, co, 0.), (0., 0., 1.)))
        B, Bdot = spin @ B, spin @ Bdot
        p, v = spin @ p, spin @ v
        if event.timing:
            rx, en = self.receiver()
            ray = p + B @ self.x[orb] - rx
            r = np.linalg.norm(ray)
            u = ray/r
            h = np.zeros_like(self.x)
            h[:2], h[orb] = -u @ en, u @ B
            h[2] = h[base+4] = 1.
            measured = (event.time_s % .09)*C
            predicted = r + self.x[2] + self.x[base+4]
            if marker_index is not None:
                h[marker_index] = 1.
                predicted += self.x[marker_index]
            residual = wrap(measured - predicted, FRAME_M)
            self.update(residual, h, ARRIVAL_SIGMA_M)
        rx, en = self.receiver()
        satpos, satvel = p + B @ self.x[orb], v + Bdot @ self.x[orb]
        ray = satpos - rx
        r = np.linalg.norm(ray)
        u = ray/r
        radial = u @ satvel
        rotation = OMEGA*(u[0]*satpos[1] - u[1]*satpos[0])
        rate = radial / (1. + (radial-rotation)/C)
        slope = (satvel - radial*u)/r
        h = np.zeros_like(self.x)
        h[:2], h[orb] = -slope @ en, slope @ B + u @ Bdot
        h[3] = h[rf_index] = 1.
        y = -C * event.hz / event.carrier_hz
        predicted = rate + self.x[3] + self.x[rf_index]
        if is_tone:
            # The pilot's frequency centroid precedes the unique word. Advance
            # range rate to the actual centroid, using its own sample timestamp.
            dt = event.carrier_time_s - event.time_s
            radial_accel = u @ (spin @ a) + slope @ satvel
            h[4] = dt
            predicted += dt*(radial_accel + self.x[4])
        rf_sigma = getattr(event, 'rf_sigma_hz', RF_SIGMA_HZ)
        self.update(y - predicted, h, C*rf_sigma/event.carrier_hz)

    def output(self, t):
        ll = self.ref + self.x[[1, 0]] / self.scale
        # Convert covariance of the angular coordinates to local EN metres.
        n, e = local_scale(ll) / self.scale
        return (t, *ll, math.sqrt(self.P[0, 0])*e, math.sqrt(self.P[1, 1])*n, self.P[0, 1]*e*n)


class LiveReceiver:
    """Deliver each completed packet immediately and call output on a 1 Hz timer."""

    def __init__(self, inputs, prior=DEFAULT_PRIOR):
        self.nav = StationaryFilter(inputs.orbits, prior, channel3=getattr(inputs, 'channel3', False))
        self.clock = inputs.new_clock()
        self.slots = SlotClock(inputs.zero_utc) if getattr(inputs, 'full_slot_clock', False) else None
        self.before_clock = 0

    def receive(self, event):
        if event.kind == 'paging':
            self.clock.observe(event.phase_s)
            return
        if self.clock.bias_s is None:
            self.before_clock += 1
            return
        bias = self.clock.bias_s
        if self.slots is not None:
            bias = self.slots.correction(event.time_s, bias, self.nav.x[3])
        self.nav.observe(event, bias)
        if (self.slots is not None and event.full_slot and
                (self.slots.anchor_s is None or event.time_s > self.slots.anchor_s)):
            self.slots.observe(event, self.clock.bias_s, self.nav.receiver()[0], self.nav.catalog)

    def output(self, tick):
        return self.nav.output(tick)


def replay(inputs, *, prior=DEFAULT_PRIOR, events=None, integrity=False, ordered=False):
    """Offline scheduler and profiler for the same packet and timer callbacks."""
    receiver = LiveReceiver(inputs, prior)
    service = SatelliteIntegrity(receiver) if integrity else receiver
    if ordered:
        service = LaggedReceiver(service)
    rows, timings, output_ms = [], [], []
    def emit(t):
        start_ns = perf_counter_ns()
        rows.append(service.output(t))
        output_ms.append((perf_counter_ns() - start_ns)/1e6)
    tick, last_tick = math.ceil(inputs.start_s), math.floor(inputs.end_s)
    for event in inputs.events() if events is None else events:
        while tick <= last_tick and tick < event.available_s:
            emit(tick)
            tick += 1
        if event.available_s > last_tick:
            break
        start_ns = perf_counter_ns()
        service.receive(event)
        timings.append((perf_counter_ns() - start_ns)/1e6)
    while tick <= last_tick:
        emit(tick)
        tick += 1
    state = service if ordered else receiver
    nav, clock, slot_clock = state.nav, state.clock, state.slots
    metrics = {'processed_count': len(timings), 'before_clock_count': state.before_clock,
               'late_count': nav.late_count, 'outlier_count': nav.outlier_count,
               'satellites': sorted(nav.sats), 'paging_bias_s': clock.bias_s,
               'update_median_ms': float(np.median(timings)) if timings else None,
               'update_p99_ms': float(np.percentile(timings, 99)) if timings else None,
               'output_p99_ms': float(np.percentile(output_ms, 99)) if output_ms else None,
               'output_max_ms': max(output_ms, default=None),
               'update_max_ms': max(timings, default=None)}
    if slot_clock is not None:
        metrics.update(full_slot_count=slot_clock.count, full_slot_clock_bias_s=slot_clock.bias_s)
    if ordered:
        metrics.update(reorder_count=service.reorder_count, replayed_count=service.reprocessed_count,
                       expired_count=service.dropped_late_count, peak_lag_events=service.peak_history)
    return np.asarray(rows), metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('day', choices=('1125', '1129', '1130'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--start', type=float, default=0.)
    parser.add_argument('--omit', type=int, action='append')
    parser.add_argument('--integrity', action='store_true', help='include satellite-deletion and absolute payload-epoch uncertainty')
    parser.add_argument('--ordered', action='store_true', help='assimilate late packets within a fixed two-second lag')
    sensors = parser.add_mutually_exclusive_group()
    sensors.add_argument('--channel3', action='store_true', help='also use identity-checked Channel 3 pilots and UWs')
    sensors.add_argument('--waveform', action='store_true', help='also use full-slot UTC and pilot-conditioned RF variance')
    sensors.add_argument('--messaging', action='store_true', help='also use identified Channel 11 acquisition bursts')
    parser.add_argument('--prior', type=float, nargs=2, metavar=('LAT', 'LON'), default=DEFAULT_PRIOR)
    args = parser.parse_args()
    input_class = RunInputs
    if args.channel3:
        from analysis.stationary_tones import AugmentedInputs
        input_class = AugmentedInputs
    elif args.waveform:
        from analysis.stationary_pilots import PilotInputs
        input_class = PilotInputs
    elif args.messaging:
        from analysis.stationary_messaging import MessagingInputs
        input_class = MessagingInputs
    inputs = input_class(ROOT, args.day, args.start, args.omit)
    inputs.full_slot_clock = args.waveform or args.messaging
    rows, stats = replay(inputs, prior=args.prior, integrity=args.integrity, ordered=args.ordered)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', newline='', encoding='utf8') as target:
        writer = csv.writer(target)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()
