"""Stage 9.4 executable; existing 17-state ES-EKF and evidence gates.

Run --help for modes. Real fusion is an evidence-bearing Python provider API;
no real project recording is currently admitted. No hardware is opened here.
"""
from pathlib import Path
import argparse
import csv
import importlib
import json
import os
import sys
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parent
for directory in (ROOT / 'src', ROOT / 'tools', ROOT / '.audit_dependencies'):
    sys.path.insert(0, str(directory))
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(key, '1')
import numpy as np


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def table(path, rows):
    if not rows:
        path.write_text('status\nunavailable\n', encoding='utf-8')
        return
    with path.open('x', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def navigation_row(time, vector, covariance):
    """Display conversion only; height is WGS84 ellipsoid, heading true NED."""
    from honeywell_nav.frames import WGS84_A, WGS84_F, ned_to_ecef
    from honeywell_nav.quaternion import rotation_matrix
    x = np.asarray(vector); p = np.asarray(covariance)
    r = x[:3]; rho = np.hypot(r[0], r[1]); e2 = WGS84_F * (2-WGS84_F)
    if np.linalg.norm(r) < 1e6:
        raise ValueError('geodetic display requires a terrestrial position')
    lon = np.arctan2(r[1], r[0]); lat = np.arctan2(r[2], rho*(1-e2))
    for _ in range(15):
        n = WGS84_A / np.sqrt(1-e2*np.sin(lat)**2)
        lat = np.arctan2(r[2]+e2*n*np.sin(lat), rho)
    n = WGS84_A / np.sqrt(1-e2*np.sin(lat)**2)
    height = rho*np.cos(lat)+r[2]*np.sin(lat)-n*(1-e2*np.sin(lat)**2)
    b = ned_to_ecef(lat, lon).T @ rotation_matrix(x[6:10])
    roll = np.arctan2(b[2, 1], b[2, 2]); pitch = np.arcsin(np.clip(-b[2, 0], -1, 1))
    heading = np.arctan2(b[1, 0], b[0, 0]) % (2*np.pi)
    row = dict(time_s=float(time), latitude_deg=float(np.degrees(lat)), longitude_deg=float(np.degrees(lon)),
               ellipsoid_altitude_m=float(height), roll_deg=float(np.degrees(roll)),
               pitch_deg=float(np.degrees(pitch)), heading_deg=float(np.degrees(heading)))
    for names, values in [(['ecef_'+a+'_m' for a in 'xyz'], x[:3]),
                          (['ecef_v'+a+'_mps' for a in 'xyz'], x[3:6]),
                          (['accel_bias_'+a+'_mps2' for a in 'xyz'], x[10:13]),
                          (['gyro_bias_'+a+'_radps' for a in 'xyz'], x[13:16]),
                          (['position_sigma_'+a+'_m' for a in 'xyz'], np.sqrt(np.diag(p)[:3])),
                          (['velocity_sigma_'+a+'_mps' for a in 'xyz'], np.sqrt(np.diag(p)[3:6]))]:
        row.update(zip(names, map(float, values)))
    row.update(frequency_offset_fractional=float(x[16]), frequency_drift_per_s=float(x[17]),
               frequency_offset_sigma=float(np.sqrt(p[15, 15])), frequency_drift_sigma_per_s=float(np.sqrt(p[16, 16])))
    return row


def export_navigation(result, out):
    rows = [navigation_row(h['time_s'], h.get('nominal_state', h.get('state')), h['covariance'])
            for h in result['history']]
    table(out/'navigation.csv', rows)
    table(out/'measurement_updates.csv', result.get('innovations', []))
    satellite_rows = []
    for update in result.get('innovations', []):
        if update['sensor'] != 'doppler':
            continue
        for i, key in enumerate(update.get('acquisition_ids') or []):
            satellite_rows.append(dict(time_s=update['time_s'], acquisition_id=key,
                accepted=update['accepted'], reason=update['reason'],
                innovation_hz=update['innovation'][i], postfit_residual_hz=update['postfit_residual_hz'][i]))
    table(out/'satellite_measurements.csv', satellite_rows)
    if not rows:
        return
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 2, figsize=(12, 10), layout='constrained')
    t = [r['time_s'] for r in rows]
    for ax, fields, label in zip(axes.flat,
        [['ecef_'+a+'_m' for a in 'xyz'], ['ecef_v'+a+'_mps' for a in 'xyz'],
         ['roll_deg', 'pitch_deg', 'heading_deg'], ['position_sigma_'+a+'_m' for a in 'xyz'],
         ['accel_bias_'+a+'_mps2' for a in 'xyz'], ['gyro_bias_'+a+'_radps' for a in 'xyz']],
        ['ECEF position (m)', 'ECEF velocity (m/s)', 'NED attitude (deg)', 'Position marginal sigma (m)',
         'Body accel bias (m/s²)', 'Body gyro bias (rad/s)']):
        for field in fields:
            ax.plot(t, [r[field] for r in rows], label=field)
        ax.set(xlabel='Time (s)', ylabel=label); ax.legend(fontsize=6); ax.grid(alpha=.2)
    fig.suptitle('SYNTHETIC navigation' if result.get('all_measurements_synthetic') else 'Real navigation — accuracy unvalidated')
    fig.savefig(out/'navigation.png', dpi=140); plt.close(fig)
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), layout='constrained')
    for axis in 'xyz':
        axes[0].plot(t, [r['velocity_sigma_'+axis+'_mps'] for r in rows], label=axis)
    axes[0].set(ylabel='Velocity marginal sigma (m/s)'); axes[0].legend()
    for field in ('frequency_offset_fractional', 'frequency_drift_per_s'):
        axes[1].plot(t, [r[field] for r in rows], label=field)
    axes[1].set(ylabel='Oscillator (fractional SI)'); axes[1].legend()
    for accepted in (True, False):
        selected = [r for r in satellite_rows if r['accepted'] == accepted]
        axes[2].scatter([r['time_s'] for r in selected], [r['innovation_hz'] for r in selected],
                        s=8, label='accepted' if accepted else 'rejected')
    axes[2].set(xlabel='Time (s)', ylabel='Doppler innovation (Hz)'); axes[2].legend()
    fig.savefig(out/'uncertainty_oscillator_doppler.png', dpi=140); plt.close(fig)
    if result.get('all_measurements_synthetic') and 'position_truth_ned_m' in result['history'][0]:
        h = result['history']; truth = np.array([v['position_truth_ned_m'] for v in h])
        estimate = np.array([v['position_estimate_ned_m'] for v in h])
        fig, axes = plt.subplots(1, 3, figsize=(14, 4), layout='constrained')
        axes[0].plot(truth[:, 1], truth[:, 0], label='truth')
        axes[0].plot(estimate[:, 1], estimate[:, 0], label='estimate')
        axes[0].set(xlabel='East (m)', ylabel='North (m)'); axes[0].legend()
        axes[1].plot(t, [v['position_error_m'] for v in h], label='3D error')
        axes[1].plot(t, [v['horizontal_95_ellipse_major_m'] for v in h], label='95% horizontal ellipse major')
        axes[1].set(xlabel='Time (s)', ylabel='Meters'); axes[1].legend(fontsize=7)
        axes[2].plot(t, [v['velocity_error_mps'] for v in h]); axes[2].set(xlabel='Time (s)', ylabel='Velocity error (m/s)')
        fig.suptitle('SYNTHETIC truth validation; conditional model uncertainties')
        fig.savefig(out/'synthetic_validation.png', dpi=140); plt.close(fig)


def synthetic(args):
    from honeywell_nav.simulation.config import Parameters
    from honeywell_nav.simulation.orbits import prepare_geometry
    from evaluate_stage72_handoff import trial
    p = Parameters(duration_s=args.duration)
    if args.duration <= 35:
        raise ValueError('synthetic duration must exceed the 35 s acquisition handoff')
    geometry = prepare_geometry(p, ROOT/'tests/data/orbits')
    # This tested orchestration runs Stage 7.1, disjoint Stage 7.2, then full EKF.
    result = trial(p, geometry, args.seed, args.trajectory == 'moving')
    result['all_measurements_synthetic'] = True
    save(args.output/'result.json', result)
    if not result.get('attitude_accepted') or result['summary']['failure']:
        raise ValueError('synthetic acquisition/filter failed; see result.json')
    export_navigation(result, args.output)
    return dict(status='completed', mode='synthetic', all_measurements_synthetic=True,
                summary=result['summary'], accuracy='synthetic truth only')


def stationary(args):
    from validate_v5_recording import run
    from honeywell_nav.recorded_sensors import sha256
    expected = '27f8b3c23054b8a6242cc70b0fc437d3db03e052cc70ac9b23ecbb776fd292c5'
    if sha256(args.sensor_csv) != expected:
        raise ValueError('stationary mode requires the exact Stage 8.5 November 17 V5 recording')
    run(args.sensor_csv, args.output/'diagnostics', ROOT/'HoneywellDashboard_20261116_005830.csv')
    return dict(status='diagnostics_only', mode='stationary', navigation_admitted=False,
                navigation_quantities=None, accuracy=None,
                reason='Missing verified mounting, conversion timing/freshness, calibration, noise and independent state prior. No independent navigation truth.',
                replay='Not run: diagnostic sensor analysis is justified; a fabricated navigation seed is not.')


def historical(args):
    from compare_real_iridium_orbit import run
    run(args.tle, args.output/'comparison')
    summary = json.loads((args.output/'comparison/summary.json').read_text())
    return dict(status='conditional_comparison_only', mode='historical-doppler', navigation_admitted=False,
                navigation_quantities=None, accuracy=None, comparison=summary,
                interpretation='Fitted time and common frequency shift are conditional estimates, not verified clock calibrations.')


RF_REQUIREMENTS = ('simultaneous_capture', 'absolute_utc_mapping', 'dated_norad_association',
                   'nominal_carrier', 'frequency_covariance', 'shared_clock_correlations',
                   'transmitter_priors', 'orbit_uncertainty', 'lever_arm', 'noise_calibration')


@dataclass(frozen=True)
class FusionSeed:
    """Full post-initialization joint posterior, including transmitter nuisances."""
    state: object
    joint_covariance: object
    time_s: float
    provenance: str
    consumed_ids: frozenset

    def __post_init__(self):
        from honeywell_nav.state import OscillatorState
        from honeywell_nav.covariance import checked_covariance
        from honeywell_nav.sensor_measurements.common import evidence, finite
        if not isinstance(self.state, OscillatorState):
            raise TypeError('17-state oscillator navigation required')
        evidence(self.provenance, 'independent initialization')
        finite(self.time_s, 'seed time')
        n = len(self.joint_covariance)
        if n < 20:
            raise ValueError('navigation, barometric and transmitter joint posterior required')
        p = checked_covariance(self.joint_covariance, n); p.setflags(write=False)
        object.__setattr__(self, 'joint_covariance', p)
        object.__setattr__(self, 'consumed_ids', frozenset(self.consumed_ids))


def verify_evidence(record):
    """Hash-bound external evidence; assertions remain the provider's responsibility."""
    from honeywell_nav.recorded_sensors import sha256
    from honeywell_nav.sensor_measurements.common import evidence
    evidence(record['verification'], 'independent verification')
    if sha256(record['path']) != record['sha256']:
        raise ValueError('RF evidence hash mismatch')


def run_real_fusion(spec, *, synthetic_test_fixture=False):
    """Future provider interface. Provider supplies independently verified objects.

    Required: sensor_csv, contract_path, seed (FusionSeed), noise, noise_evidence,
    max_step_s, rf_tracker (DopplerTracker sharing the complete seed joint bank),
    magnetic_model/covariance_t2, pressure_variance_pa2, rf_events and admission.
    RF events: dict(batch=DopplerBatch, model=DopplerModel, evidence={...}).
    Each RF evidence set uses RF_REQUIREMENTS. Satellites must come from the
    existing OrbitPropagator; admission evidence accounts for orbit uncertainty.
    No default physical parameters, interpolation, or clock alignment is supplied.
    """
    from honeywell_nav.recorded_sensors import load_csv, adapt, SensorContract
    from honeywell_nav.sensor_measurements.common import evidence
    from honeywell_nav.covariance import predict_with_covariance
    from honeywell_nav.measurement_update import correct, NisGate
    from honeywell_nav.oscillator import lift_prediction
    data = adapt(load_csv(spec['sensor_csv']), SensorContract.from_json(spec['contract_path']))
    admission = spec['admission']
    scenario = 'synthetic_test_fixture' if synthetic_test_fixture else 'real'
    if admission['scenario_kind'] != scenario or admission['sensor_sha256'] != data.contract.dataset_sha256:
        raise ValueError('real simultaneous dataset binding required')
    evidence(spec['noise_evidence'], 'calibrated noise')
    for key in RF_REQUIREMENTS:
        verify_evidence(admission[key])
    seed = spec['seed']; rf = spec['rf_tracker']; tracker = rf.tracker
    if not isinstance(seed, FusionSeed):
        raise TypeError('FusionSeed with complete joint posterior required')
    if not np.allclose(tracker._joint(), seed.joint_covariance, rtol=1e-12, atol=0):
        raise ValueError('complete seed joint covariance must retain all nuisance correlations')
    if tracker.time != seed.time_s:
        raise ValueError('seed/tracker epoch mismatch')
    state = seed.state; p = seed.joint_covariance[:17, :17].copy(); time = seed.time_s
    tracker._seen = seed.consumed_ids
    rf_events = []
    for event in spec['rf_events']:
        for key in RF_REQUIREMENTS:
            verify_evidence(event['evidence'][key])
        batch = event['batch']; model = event['model']
        if batch is None or batch.measurement.timestamp_s <= time:
            raise ValueError('fresh post-initialization real RF required')
        if not synthetic_test_fixture:
            from honeywell_nav.orbits.propagation import OrbitPropagator
            service = event['orbit_propagator']
            if not isinstance(service, OrbitPropagator):
                raise TypeError('existing SGP4 OrbitPropagator required')
            records, assignments = event['tle_records'], event['carrier_assignments']
            if len(records) != len(batch.satellites) or len(assignments) != len(records):
                raise ValueError('one admitted TLE/carrier per batch satellite required')
            for sat, record, assignment in zip(batch.satellites, records, assignments):
                if assignment.synthetic:
                    raise ValueError('synthetic carrier prohibited in real fusion')
                predicted = service.propagate(record, event['epoch_utc'])
                expected = service.to_satellite_state(predicted, assignment, event['time_mapping'],
                    orbit_uncertainty_policy=event['orbit_uncertainty_policy'])
                if (sat.satellite_id != expected.satellite_id or sat.timestamp_s != expected.timestamp_s
                        or sat.carrier_hz != expected.carrier_hz or sat.transmitter_key != expected.transmitter_key
                        or sat.transmitter_offset != expected.transmitter_offset
                        or not np.array_equal(sat.position_e_m, expected.position_e_m)
                        or not np.array_equal(sat.velocity_e_mps, expected.velocity_e_mps)):
                    raise ValueError('Doppler batch differs from verified SGP4/carrier/time mapping')
        rf_events.append((batch.measurement.timestamp_s, 'doppler', event))
    if not rf_events:
        raise ValueError('no admitted simultaneous Doppler observations; no synthetic substitution')
    corrections = [(e.acquisition.timestamp_s, e.kind, e) for e in data.events
                   if e.kind != 'imu' and e.acquisition.timestamp_s > time] + rf_events
    corrections.sort(key=lambda e: e[0]); index = 0; history = []; logs = []
    def record():
        history.append(dict(time_s=float(time), state=state.as_vector().tolist(), covariance=p.tolist()))
    record()
    for event in data.events:
        if event.kind != 'imu' or event.acquisition.timestamp_s <= seed.time_s:
            continue
        a = event.acquisition
        if (not a.fresh or a.invalid_reason or event.value is None or a.observation_id in tracker._seen
                or abs(event.interval_start_s-time) > 1e-9
                or a.timestamp_s-event.interval_start_s > data.contract.maximum_interval_s):
            raise ValueError('invalid, reused, missing or overlapping physical IMU interval')
        endpoint = a.timestamp_s
        pending = []
        while index < len(corrections) and corrections[index][0] <= endpoint:
            pending.append(corrections[index]); index += 1
        for target, kind, item in pending + [(endpoint, 'endpoint', None)]:
            if target < time:
                raise ValueError('out-of-order event')
            if target > time:
                dt = target-time
                pred = predict_with_covariance(state, p, event.value, dt, spec['noise'],
                    max_step_s=spec['max_step_s'], max_interval_s=data.contract.maximum_interval_s)
                tracker.transport_prediction(pred, dt); state, p, time = pred.state, pred.covariance, target
            if kind == 'endpoint':
                continue
            post = None; ids = None
            if kind == 'doppler':
                batch, model = item['batch'], item['model']; ids = list(batch.acquisition_ids)
                result = rf.update(state, p, batch, model, state_time_s=time)
                post = (batch.measurement.value-model.predict(result.state).value).tolist()
            elif kind == 'pressure':
                result = tracker.update(state, p, item.acquisition, item.value,
                    spec['pressure_variance_pa2'], unit='Pa', state_time_s=time)
            elif kind == 'magnetic':
                mag = spec['magnetic_model']
                m = mag.prepare(state, item.acquisition, item.value, spec['magnetic_covariance_t2'], unit='T')
                prior = lift_prediction(mag.predict(state, time))
                result = correct(state, p, m, lambda s: lift_prediction(mag.predict(s, time)),
                    state_time_s=time, gate=NisGate(confidence=.99), seen_observation_ids=tracker._seen)
                tracker.transport_navigation_correction(result, prior.jacobian, m.covariance)
                tracker._seen = result.seen_observation_ids
            else:
                raise ValueError('unsupported sensor event')
            state, p = result.state, result.covariance
            logs.append(dict(time_s=float(time), sensor=kind, accepted=result.accepted, reason=result.reason,
                acquisition_ids=ids, innovation=None if result.innovation is None else result.innovation.tolist(),
                postfit_residual_hz=post, nis=result.nis))
        tracker._seen = tracker._seen | {a.observation_id}; record()
    if index != len(corrections):
        raise ValueError('measurements outside verified IMU coverage')
    return dict(status='completed', history=history, innovations=logs, accuracy=None,
                absolute_navigation_accuracy_validated=False, all_measurements_synthetic=synthetic_test_fixture)


def real_fusion(args):
    if args.hwa2_reexport:
        from honeywell_nav.acquisition_hwa2 import reexport
        reexport(args.hwa2_reexport, args.output/'hwa2_diagnostics')
    if not args.fusion_provider:
        return dict(status='refused', mode='real-fusion', navigation_admitted=False,
            navigation_quantities=None, accuracy=None,
            reasons=['No SensorContract, simultaneous admitted RF, independent seed/noise or nuisance priors supplied.',
                     'October 30 SDR and November 17 V5 are different sessions and cannot be fused.'])
    module, name = args.fusion_provider.split(':', 1)
    result = run_real_fusion(getattr(importlib.import_module(module), name)())
    save(args.output/'result.json', result); export_navigation(result, args.output)
    return dict(status='completed', mode='real-fusion', accuracy=None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['synthetic', 'stationary', 'historical-doppler', 'real-fusion'])
    parser.add_argument('--output', type=Path, required=True, help='Fresh output directory; never overwritten')
    parser.add_argument('--duration', type=float, default=65, help='Synthetic duration, seconds (>35)')
    parser.add_argument('--seed', type=int, default=731000)
    parser.add_argument('--trajectory', choices=['stationary', 'moving'], default='moving')
    parser.add_argument('--sensor-csv', type=Path, default=ROOT/'docs/stage85_v1/inputs/HoneywellV5_20261117_005329.csv')
    parser.add_argument('--tle', type=Path, default=Path('C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt'))
    parser.add_argument('--fusion-provider', help='Trusted local module:function returning the documented real-fusion spec')
    parser.add_argument('--hwa2-reexport', type=Path, help='Real-fusion: verify/reexport an existing HWA2 capture for diagnostics only')
    args = parser.parse_args(argv); args.output.mkdir(parents=True, exist_ok=False)
    try:
        summary = {'synthetic': synthetic, 'stationary': stationary, 'historical-doppler': historical,
                   'real-fusion': real_fusion}[args.mode](args)
    except Exception as exc:
        summary = dict(status='failed', mode=args.mode, navigation_admitted=False,
                       error=type(exc).__name__+': '+str(exc))
    summary['HWA2'] = 'Software-tested and AVR-compiled; NOT flashed or independently approved. Poll/read timestamps are not conversion epochs.'
    save(args.output/'summary.json', summary)
    print(json.dumps(summary, indent=2, allow_nan=False))
    return 0 if summary['status'] in ('completed', 'diagnostics_only', 'conditional_comparison_only') else 2


if __name__ == '__main__':
    raise SystemExit(main())
