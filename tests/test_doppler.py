"""Stage 5 synthetic physics, local Jacobians, clock and nuisance regressions."""

from pathlib import Path
import sys
import unittest
import warnings
import re
from dataclasses import replace

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))

from honeywell_nav import EarthModel, ImuSample, NominalState, predict
from honeywell_nav.state import OscillatorState, OscillatorError
from honeywell_nav.oscillator import FrequencyNoise, lift_model, lift_prediction
from honeywell_nav.covariance import predict_with_covariance
from honeywell_nav.error_dynamics import continuous_matrices
from honeywell_nav.measurement_update import (CorrectionEngine, Measurement, MeasurementPrediction,
                                             NisGate, InvalidInnovationCovariance, inject_error, reset_jacobian)
from honeywell_nav.process_noise import (ProcessNoise, NoiseDensity, ACCEL_UNIT, GYRO_UNIT,
                                        ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT)
from honeywell_nav.doppler import (SPEED_OF_LIGHT_MPS, SatelliteState, DopplerModel,
                                  DopplerTracker, prepare_batch)
from honeywell_nav.synthetic_doppler import CircularSatellite, simulate_epoch, oscillator_truth_step
from honeywell_nav.observability import analyze
from honeywell_nav.frames import geodetic_to_ecef, ned_to_ecef
from honeywell_nav.sensor_measurements.common import Acquisition
from honeywell_nav.sensor_measurements.barometric import (PressureReference, PressureChecks,
                                                          BarometerModel, BarometerTracker)

ORIGIN = geodetic_to_ecef(0.8, -1.6, 250)
UP = -ned_to_ecef(0.8, -1.6)[:, 2]


def setUpModule():
    # Record (not discard) expected rank-deficient covariance roundoff warnings.
    # Unexpected warnings fail teardown. Production validation is unchanged.
    global _warning_context, _warning_records
    _warning_context = warnings.catch_warnings(record=True)
    _warning_records = _warning_context.__enter__()
    warnings.simplefilter("always", RuntimeWarning)


def tearDownModule():
    _warning_context.__exit__(None, None, None)
    unexpected = [w for w in _warning_records if "roundoff-scale negative eigenvalue" not in str(w.message)]
    if unexpected:
        raise AssertionError([str(w.message) for w in unexpected])
    values = [float(re.search(r"eigenvalue ([^;]+)", str(w.message)).group(1)) for w in _warning_records]
    print(f"\nDoppler test covariance warnings recorded={len(values)}, "
          f"minimum scaled eigenvalue={min(values, default=0):.6g}; no clipping/repair")


def nav_noise():
    return ProcessNoise(*[NoiseDensity(x, u) for x, u in zip((0.003, 0.0001, 1e-5, 1e-7),
                        (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT))])


def clock_noise(y=1e-11, d=3e-12):
    return FrequencyNoise(nav_noise(), y, d, "1/sqrt(s)", "1/s/sqrt(s)")


def navigation(v=None):
    return NominalState(ORIGIN, [0, 0, 0] if v is None else v, [1, 0, 0, 0])


def augmented(v=None, y=2e-7, d=3e-9):
    return OscillatorState.from_navigation(navigation(v), y, d)


def barometer(p, time=0):
    model = BarometerModel(PressureReference(100000, 25, ORIGIN, UP, 250, "synthetic datum", 10000,
                                             "independent synthetic pressure prior"), PressureChecks(50000, 110000))
    return BarometerTracker(model, p, timestamp_s=time)


def orbits(count=8):
    # Arrange above-horizon circular orbits around a synthetic site, with diverse
    # directions/velocity planes; no real constellation ephemerides or carriers.
    result = []
    north, east = ned_to_ecef(0.8, -1.6)[:, :2].T
    for i in range(count):
        az = i*2*np.pi/count
        elevation = np.deg2rad(25+8*(i%6))
        line = UP*np.sin(elevation)+(north*np.cos(az)+east*np.sin(az))*np.cos(elevation)
        radius = 7100000+10000*i
        radial = ORIGIN@line
        distance = -radial+np.sqrt(radial**2+radius**2-ORIGIN@ORIGIN)
        rhat = (ORIGIN+distance*line)/radius
        trial = north*np.cos(az+0.7)+east*np.sin(az+0.7)
        normal = np.cross(rhat, trial)
        normal /= np.linalg.norm(normal)
        inc = np.arccos(normal[2])
        raan = np.arctan2(normal[0], -normal[1])
        p = np.array([np.cos(raan), np.sin(raan), 0])
        q = np.cross(normal, p)
        phase = np.arctan2(rhat@q, rhat@p)
        result.append(CircularSatellite(f"S{i}", "synthetic-A" if i%2 else "synthetic-B",
                                       0.8e9+0.05e9*i, radius, inc, raan, phase, (i-3)*1e-9, f"TX{i}"))
    return tuple(result)


def batch_at(sats, values, variance=0.04, time=0, epoch="run"):
    acquisitions = [Acquisition("carrier:"+s.satellite_id, epoch, repr(time), time, True) for s in sats]
    return prepare_batch(sats, acquisitions, values, np.eye(len(sats))*variance, unit="Hz")


class OscillatorTests(unittest.TestCase):
    def test_state_and_error_layout_injection_reset(self):
        state = augmented()
        self.assertEqual(state.as_vector().shape, (18,))
        assert_allclose(OscillatorState.from_vector(state.as_vector()).as_vector(), state.as_vector(), atol=0)
        d = np.zeros(17)
        d[6:9], d[15], d[16] = [0.1, -0.2, 0.05], 1e-8, -1e-10
        changed = inject_error(state, d)
        self.assertAlmostEqual(changed.frequency_offset, 2.1e-7, places=20)
        self.assertAlmostEqual(changed.frequency_drift, 2.9e-9, places=20)
        assert_allclose(OscillatorError.from_vector(d).as_vector(), d, atol=0)
        assert_allclose(reset_jacobian(d)[15:, 15:], np.eye(2), atol=0)
        self.assertEqual(reset_jacobian(d).shape, (17, 17))

    def test_clock_dynamics_and_exact_discrete_diffusion(self):
        state, imu = augmented(), ImuSample([0, 0, 0], [0, 0, 0])
        dt, sy, sd = 0.3, 2e-9, 5e-10
        result = predict_with_covariance(state, np.zeros((17, 17)), imu, dt, clock_noise(sy, sd))
        self.assertAlmostEqual(result.state.frequency_offset, state.frequency_offset+state.frequency_drift*dt, places=20)
        assert_allclose(result.phi[15:, 15:], [[1, dt], [0, 1]], atol=2e-16)
        expected = [[sy*sy*dt+sd*sd*dt**3/3, sd*sd*dt*dt/2],
                    [sd*sd*dt*dt/2, sd*sd*dt]]
        assert_allclose(result.qd[15:, 15:], expected, atol=1e-32, rtol=2e-14)
        legacy = predict(navigation(), imu, dt)
        assert_allclose(result.state.as_vector()[:16], legacy.as_vector(), atol=0)
        f, g = continuous_matrices(state, imu)
        self.assertEqual(g.shape, (17, 14))
        assert_allclose(f[15:, 15:], [[0, 1], [0, 0]])
        assert_allclose(g[15:, 12:], np.eye(2))

    def test_clock_truth_monte_carlo_independent_brownian_bridge(self):
        rng, state, n = np.random.default_rng(502), augmented(y=0, d=0), 4000
        noise, dt = clock_noise(2e-9, 5e-10), 0.3
        samples = np.array([oscillator_truth_step(state, dt, noise, rng).as_vector()[-2:] for _ in range(n)])
        expected = np.array([[4e-18*dt+2.5e-19*dt**3/3, 2.5e-19*dt*dt/2],
                             [2.5e-19*dt*dt/2, 2.5e-19*dt]])
        chol = np.linalg.cholesky(expected)
        whitened = np.linalg.solve(chol, samples.T)
        assert_allclose(np.cov(whitened), np.eye(2), atol=0.065, rtol=0)

    def test_correction_engine_augmented_and_legacy_model_adapter(self):
        state = augmented()
        p = np.diag([1.0]*15+[1e-12, 1e-16])
        h = np.zeros((1, 17)); h[0, 15] = 1e9
        model = lambda s: MeasurementPrediction(1e9*s.frequency_offset, h, "Hz")
        obs = Measurement(205.0, 0.25, "Hz", "offset", 0)
        result = CorrectionEngine().update(state, p, obs, model, state_time_s=0)
        self.assertTrue(result.accepted)
        self.assertEqual(result.error_mean.as_vector().shape, (17,))
        self.assertGreater(result.state.frequency_offset, state.frequency_offset)
        tracker = barometer(p)
        lifted = lift_model(tracker.model.predict)
        self.assertEqual(lifted(state).jacobian.shape, (1, 17))
        self.assertTrue(np.all(lifted(state).jacobian[:, 15:] == 0))
        with self.assertRaises(ValueError):
            CorrectionEngine().update(state, p, obs, tracker.model.predict, state_time_s=0)

    def test_invalid_units_nonfinite_and_timesteps(self):
        for sy in (-1, np.nan, np.inf, 1e200, 1e-200):
            with self.assertRaises(ValueError):
                clock_noise(sy, 0)
        with self.assertRaises(ValueError):
            FrequencyNoise(nav_noise(), 1, 1, "ppm/sqrt(s)", "1/s/sqrt(s)")
        with self.assertRaises(ValueError):
            augmented(y=np.nan)
        with self.assertRaises(ValueError):
            predict_with_covariance(augmented(), np.eye(17), ImuSample([0]*3, [0]*3), 0, clock_noise())
        with self.assertRaises(ValueError):
            predict_with_covariance(augmented(), np.eye(15), ImuSample([0]*3, [0]*3), 0.01, clock_noise())

    def test_augmented_attitude_clock_reset_cross_covariance(self):
        state = augmented()
        p = np.diag([1.0]*15+[1e-12, 1e-16])
        p[6, 15] = p[15, 6] = 2e-7
        p[7, 15] = p[15, 7] = -1e-7
        h = np.zeros((1, 17)); h[0, 15] = 1e9
        model = lambda s: MeasurementPrediction(1e9*s.frequency_offset, h, "Hz")
        obs = Measurement(220, 0.25, "Hz", "clock-and-attitude", 0)
        result = CorrectionEngine().update(state, p, obs, model, state_time_s=0)
        self.assertTrue(result.accepted)
        self.assertGreater(np.linalg.norm(result.injected_error.attitude_b), 0)
        a = np.eye(17)-result.gain@h
        before_reset = a@p@a.T+result.gain@obs.covariance@result.gain.T
        assert_allclose(result.covariance, result.reset@before_reset@result.reset.T, atol=1e-16)
        assert_allclose(result.covariance[6:9, 15:], result.reset[6:9, 6:9]@before_reset[6:9, 15:], atol=1e-25)
        assert_allclose(result.error_mean.as_vector(), np.zeros(17), atol=0)


class DopplerGeometryTests(unittest.TestCase):
    def test_approaching_receding_frequency_scaling_clock_sign(self):
        receiver = OscillatorState.from_navigation(NominalState([6378137, 0, 0], [0]*3, [1, 0, 0, 0]), 2e-7, 0)
        sats = [SatelliteState("S"+str(i), "synthetic", [7378137, 0, 0], [v, 0, 0], f,
                                3e-7, "TX"+str(i), 0, "synthetic exact carrier")
                for i, (v, f) in enumerate(((-100, 1e9), (100, 2e9)))]
        actual = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3).predict(receiver)
        assert_allclose(actual.value, [1e9/SPEED_OF_LIGHT_MPS*100+100,
                                       -2e9/SPEED_OF_LIGHT_MPS*100+200], atol=2e-13)
        assert_allclose(actual.jacobian[:, 15], [-1e9, -2e9], atol=0)
        assert_allclose(actual.jacobian[:, 16], 0, atol=0)

    def test_all_17_jacobian_columns_with_lever_and_earth_rotation(self):
        state = OscillatorState(ORIGIN, [12, -3, 2], [0.9, 0.2, -0.1, 0.3],
                                [0.01, -0.02, 0.03], [0.001, -0.002, 0.003], 2e-7, 3e-9)
        sats = tuple(o.at(0) for o in orbits(6))
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0.4, -0.2, 0.1],
                             gyro_measurement_b_radps=[0.4, -0.1, 0.3], gyro_covariance_rad2ps2=np.zeros((3, 3)),
                             earth=EarthModel(rotation_rate=0.01))
        h = model.predict(state).jacobian
        for factor in (1.0, 0.3, 0.1):
            steps = np.r_[np.full(3, 1.0), np.full(3, 1e-3), np.full(9, 1e-4), 1e-8, 1e-8]*factor
            numerical = np.column_stack([
                (model.predict(inject_error(state, np.eye(17)[i]*step)).value
                 - model.predict(inject_error(state, -np.eye(17)[i]*step)).value)/(2*step)
                for i, step in enumerate(steps)])
            assert_allclose(numerical, h, atol=2e-6, rtol=3e-5)

    def test_antenna_velocity_earth_fixed_and_rotating_body(self):
        state = augmented()
        sat = orbits(1)[0].at(0)
        earth, lever = EarthModel(), np.array([0.4, -0.2, 0.1])
        stationary = DopplerModel([sat], timestamp_s=0, lever_arm_b_m=lever,
                                  gyro_measurement_b_radps=earth.omega_e, gyro_covariance_rad2ps2=np.zeros((3, 3)))
        r, v, *_ = stationary.geometry(state)
        assert_allclose(r, ORIGIN+lever, atol=0)
        assert_allclose(v, 0, atol=1e-20)
        rotating = DopplerModel([sat], timestamp_s=0, lever_arm_b_m=lever,
                                gyro_measurement_b_radps=earth.omega_e+[0, 0, 1], gyro_covariance_rad2ps2=np.zeros((3, 3)))
        assert_allclose(rotating.geometry(state)[1], np.cross([0, 0, 1], lever), atol=1e-16)

    def test_gyro_noise_correlates_satellites_and_reuse_guard(self):
        sats, state = tuple(o.at(0) for o in orbits(4)), augmented()
        kwargs = dict(timestamp_s=0, lever_arm_b_m=[0.4, 0.2, 0.1], gyro_measurement_b_radps=[0.1, 0.2, 0.3],
                      gyro_covariance_rad2ps2=np.eye(3)*1e-4)
        with self.assertRaises(ValueError):
            DopplerModel(sats, **kwargs)
        model = DopplerModel(sats, **kwargs, gyro_noise_independent=True)
        r = model.independent_rate_covariance(state)
        self.assertGreater(np.max(np.abs(r-np.diag(np.diag(r)))), 0)
        self.assertGreaterEqual(np.linalg.eigvalsh(r)[0], -1e-18)

    def test_circular_orbit_ecef_velocity_by_time_finite_difference(self):
        orbit = orbits(1)[0]
        expected = orbit.at(3).velocity_e_mps
        actual = (orbit.at(3.01).position_e_m-orbit.at(2.99).position_e_m)/0.02
        assert_allclose(actual, expected, atol=2e-6, rtol=1e-8)

    def test_synthetic_noise_dropout_and_tx_error(self):
        state, sats = augmented(), tuple(o.at(0) for o in orbits(8))
        kwargs = dict(timestamp_s=0, epoch_id="test", minimum_elevation_rad=0,
                      lever_arm_b_m=[0]*3, gyro_measurement_b_radps=[0]*3,
                      transmitter_errors={s.transmitter_key: 1e-9 for s in sats})
        batch = simulate_epoch(state, sats, np.eye(8)*0.04, np.random.default_rng(77), dropout_probability=0.3, **kwargs)
        self.assertIsNotNone(batch)
        self.assertGreater(len(batch.dropped_ids), 0)
        model = DopplerModel(batch.satellites, timestamp_s=0, lever_arm_b_m=[0]*3)
        error = batch.measurement.value-model.predict(state).value
        expected = np.array([s.carrier_hz*1e-9 for s in batch.satellites])
        self.assertLess(np.max(np.abs(error-expected)), 0.8)
        self.assertIsNone(simulate_epoch(state, sats, np.eye(8)*0.04, np.random.default_rng(77), dropout_probability=1, **kwargs))

    def test_batch_invalid_metadata_frequency_and_duplicates(self):
        sats = tuple(o.at(0) for o in orbits(2))
        acquisitions = [Acquisition("a", "0", str(i), 0, True) for i in range(2)]
        with self.assertRaises(ValueError):
            prepare_batch(sats, acquisitions, [1, 2], np.eye(2), unit="rad/s")
        with self.assertRaises(ValueError):
            prepare_batch(sats, [acquisitions[0]]*2, [1, 2], np.eye(2), unit="Hz")
        with self.assertRaises(ValueError):
            SatelliteState("x", "synthetic", ORIGIN, [0]*3, 0, 0, "tx", 0, "synthetic")
        with self.assertRaises(ValueError):
            DopplerModel(sats, timestamp_s=1, lever_arm_b_m=[0]*3)
        with self.assertRaises(ValueError):
            DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[1, 0, 0])


class SchmidtAndObservabilityTests(unittest.TestCase):
    def test_existing_baro_cross_preserved_in_clock_migration_and_doppler(self):
        p, state = np.eye(15), navigation()
        tracker = barometer(p)
        acq = Acquisition("pressure", "boot0", "1", 0, True)
        first = tracker.update(state, p, acq, 100000, 1, unit="Pa", state_time_s=0)
        old_cross, old_sigma = tracker.cross.copy(), tracker.nuisance.copy()
        self.assertGreater(np.linalg.norm(old_cross), 0)
        p17 = tracker.extend_receiver_clock(np.diag([1e-12, 1e-16]))
        assert_allclose(tracker.cross[:15], old_cross, atol=0)
        assert_allclose(tracker.nuisance, old_sigma, atol=0)
        aug = OscillatorState.from_navigation(first.state, 0, 0)
        sats = tuple(o.at(0) for o in orbits(4))
        keys = [s.transmitter_key for s in sats]
        bank = DopplerTracker(tracker, keys, np.eye(4)*1e-20)
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        batch = batch_at(sats, model.predict(aug).value+[0.01, -0.02, 0.03, -0.01])
        before = tracker.cross.copy()
        result = bank.update(aug, p17, batch, model, state_time_s=0)
        self.assertTrue(result.accepted)
        expected_pressure_cross = result.reset@(np.eye(17)-result.gain@model.predict(aug).jacobian)@before[:, :2]
        assert_allclose(tracker.cross[:, :2], expected_pressure_cross, atol=1e-14)
        self.assertGreater(np.linalg.norm(tracker.cross[15:, :2]), 0)
        assert_allclose(tracker.nuisance[:2, :2], old_sigma, atol=1e-12)
        self.assertGreater(np.linalg.eigvalsh(tracker._joint())[0], -1e-12)
        repeat = bank.update(result.state, result.covariance, batch, model, state_time_s=0)
        self.assertEqual(repeat.reason, "duplicate")
        again = tracker.update(result.state, result.covariance,
                               Acquisition("pressure", "boot0", "2", 0, True), 100000, 1, unit="Pa", state_time_s=0)
        self.assertTrue(again.accepted)
        self.assertIsInstance(again.state, OscillatorState)

    def test_zero_tx_uncertainty_schmidt_matches_existing_engine(self):
        state = augmented()
        p = np.diag([1.0]*15+[1e-12, 1e-16])
        tracker = barometer(p)
        sats = tuple(o.at(0) for o in orbits(4))
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        batch = batch_at(sats, model.predict(state).value+[0.1, -0.2, 0.1, 0.2])
        bank = DopplerTracker(tracker, [s.transmitter_key for s in sats], np.zeros((4, 4)))
        ordinary = CorrectionEngine().update(state, p, batch.measurement, model.predict, state_time_s=0)
        result = bank.update(state, p, batch, model, state_time_s=0)
        assert_allclose(result.state.as_vector(), ordinary.state.as_vector(), atol=1e-15)
        assert_allclose(result.covariance, ordinary.covariance, atol=2e-13)

    def test_transmitter_uncertainty_changes_S_and_is_persistent(self):
        state, p = augmented(), np.diag([1.0]*15+[1e-14, 1e-18])
        tracker = barometer(p)
        sats = tuple(o.at(0) for o in orbits(3))
        tx = np.array([[4, 1, 0], [1, 3, 0.5], [0, 0.5, 2]])*1e-18
        bank = DopplerTracker(tracker, [s.transmitter_key for s in sats], tx)
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        batch = batch_at(sats, model.predict(state).value)
        h, ht = model.predict(state).jacobian, model.transmitter_jacobian(bank.keys)
        result = bank.update(state, p, batch, model, state_time_s=0)
        assert_allclose(result.innovation_covariance, h@p@h.T+ht@tx@ht.T+batch.measurement.covariance, atol=2e-12)
        assert_allclose(tracker.nuisance[2:, 2:], tx, atol=1e-30)
        self.assertGreater(np.linalg.norm(tracker.cross[:, 2:]), 0)

    def test_shared_transmitter_error_not_averaged_away(self):
        state = augmented(y=0, d=0)
        p = np.diag([1e-10]*15+[1e-14, 1e-18])
        tracker = barometer(p)
        sats = tuple(replace(o.at(0), transmitter_key="shared", transmitter_offset=0) for o in orbits(4))
        bank = DopplerTracker(tracker, ["shared"], [[1e-18]])
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        for i in range(30):
            batch = batch_at(sats, model.predict(state).value, epoch=f"independent-{i}")
            result = bank.update(state, p, batch, model, state_time_s=0)
            self.assertTrue(result.accepted)
            state, p = result.state, result.covariance
        self.assertGreater(p[15, 15], 0.9e-18)
        self.assertAlmostEqual(tracker.nuisance[2, 2]/1e-18, 1, places=12)

    def test_doppler_gate_missing_stale_overlap_and_singular_S(self):
        state = augmented()
        p = np.diag([1e-6]*15+[1e-20, 1e-22])
        tracker = barometer(p)
        sats = tuple(o.at(0) for o in orbits(3))
        bank = DopplerTracker(tracker, [s.transmitter_key for s in sats], np.zeros((3, 3)))
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        missing = bank.update(state, p, None, None, state_time_s=0)
        self.assertEqual(missing.reason, "missing")
        bad = batch_at(sats, model.predict(state).value+100)
        rejected = bank.update(state, p, bad, model, state_time_s=0)
        self.assertEqual(rejected.reason, "nis_rejected")
        assert_allclose(rejected.covariance, p, atol=0)
        # Any reused individual carrier rejects the WHOLE vector, even if the
        # batch identity/order differs. No partially processed mixed batch.
        mixed_acq = [Acquisition("carrier:"+s.satellite_id, "run" if i == 0 else "new", repr(0), 0, True)
                     for i, s in enumerate(sats)]
        overlap = prepare_batch(sats, mixed_acq, model.predict(state).value, np.eye(3), unit="Hz")
        self.assertEqual(bank.update(state, p, overlap, model, state_time_s=0).reason, "duplicate")
        stale_sats = tuple(o.at(1) for o in orbits(3))
        stale = batch_at(stale_sats, [0, 0, 0], time=1)
        self.assertEqual(bank.update(state, p, stale, None, state_time_s=0).reason, "timestamp_mismatch")
        zero = np.zeros((17, 17))
        zero_tracker = barometer(zero)
        zero_bank = DopplerTracker(zero_tracker, [s.transmitter_key for s in sats], np.zeros((3, 3)))
        zero_batch = batch_at(sats, model.predict(state).value, variance=0)
        with self.assertRaises(InvalidInnovationCovariance):
            zero_bank.update(state, zero, zero_batch, model, state_time_s=0)
        with self.assertRaises(ValueError):
            DopplerTracker(zero_tracker, ["again"], [[0]])

    def test_finite_horizon_full_error_observability_and_tx_gauge(self):
        state, p = augmented(), np.diag([1.0]*15+[1e-12, 1e-16])
        initial_to_epoch = np.eye(17)
        hs, phis, rs, extended_hs, extended_phis = [], [], [], [], []
        orbit_list = orbits(8)
        keys = [o.transmitter_key for o in orbit_list]
        earth = EarthModel()
        imu = ImuSample(-earth.effective_gravity(ORIGIN), earth.omega_e)
        for i in range(12):
            prediction = predict_with_covariance(state, p, imu, 0.5, clock_noise(), max_step_s=0.05)
            state, p = prediction.state, prediction.covariance
            initial_to_epoch = prediction.phi@initial_to_epoch
            sats = tuple(o.at((i+1)*0.5) for o in orbit_list)
            model = DopplerModel(sats, timestamp_s=(i+1)*0.5, lever_arm_b_m=[0]*3)
            hs.append(model.predict(state).jacobian)
            phis.append(initial_to_epoch.copy())
            rs.append(np.eye(8)*0.01)
            extended_hs.append(np.hstack((hs[-1], model.transmitter_jacobian(keys))))
            full_phi = np.eye(25); full_phi[:17, :17] = initial_to_epoch
            extended_phis.append(full_phi)
        scales = np.r_[np.full(3, 1000), np.full(3, 10), np.full(3, 0.1),
                        np.full(3, 0.01), np.full(3, 0.001), 1e-6, 1e-8]
        report = analyze(hs, phis, rs, scales, relative_tolerance=1e-7)
        full_scales = np.r_[scales, np.full(8, 1e-6)]
        extended = analyze(extended_hs, extended_phis, rs, full_scales, relative_tolerance=1e-7)
        gauge = np.r_[np.zeros(15), 1, 0, np.ones(8)]/full_scales
        assert_allclose(extended.matrix@gauge, 0, atol=2e-5)
        self.assertLess(extended.rank, 25)
        self.assertGreaterEqual(report.rank, 4)
        print(f"\n6s local observability (explicit scales, relative threshold 1e-7): "
              f"known transmitters rank={report.rank}/17, free persistent transmitters rank={extended.rank}/25; "
              f"known singular values={np.array2string(report.singular_values, precision=3)}")

    def test_instantaneous_rank_and_receiver_transmitter_gauge(self):
        sats, state = tuple(o.at(0) for o in orbits(8)), augmented()
        model = DopplerModel(sats, timestamp_s=0, lever_arm_b_m=[0]*3)
        h = model.predict(state).jacobian
        columns = [3, 4, 5, 15]
        report = analyze([h[:, columns]], [np.eye(4)], [np.eye(8)*0.04], [1, 1, 1, 1e-8])
        self.assertEqual(report.rank, 4)
        assert_allclose(h[:, 16], 0, atol=0)  # instantaneous frequency drift unobservable
        ht = model.transmitter_jacobian([s.transmitter_key for s in sats])
        joint_h = np.hstack((h, ht))
        gauge = np.r_[np.zeros(15), 1.0, 0.0, np.ones(8)]
        assert_allclose(joint_h@gauge, 0, atol=0)
        full = analyze([joint_h], [np.eye(25)], [np.eye(8)*0.04],
                       np.r_[np.ones(15), 1e-8, 1e-9, np.full(8, 1e-8)])
        self.assertGreaterEqual(full.nullspace.shape[1], 17)
        print(f"\nInstantaneous scaled observability: velocity+receiver-offset rank={report.rank}/4; "
              f"full navigation+free transmitters rank={full.rank}/25; common-frequency gauge verified")

    def test_temporal_offset_drift_rank_and_scaling_validation(self):
        hs, transitions = [], []
        for t in (0, 1, 3):
            hs.append(np.array([[-1e9, 0]]))
            transitions.append(np.array([[1, t], [0, 1]]))
        report = analyze(hs, transitions, [np.eye(1)]*3, [1e-8, 1e-9])
        self.assertEqual(report.rank, 2)
        with self.assertRaises(ValueError):
            analyze(hs, transitions, [np.eye(1)]*3, [1, 0])


class EndToEndTests(unittest.TestCase):
    def run_scenario(self, velocity):
        earth, orbit_list = EarthModel(), orbits(8)
        truth_initial, p = augmented(velocity), np.diag([25.0]*3+[1.0]*3+[1e-4]*3+[1e-6]*3+[1e-8]*3)
        initial_nav = NominalState(ORIGIN+UP*0.5, np.array(velocity)+[0.7, -0.3, 0.2], [1, 0, 0, 0])
        tracker = barometer(p)
        first = tracker.update(initial_nav, p, Acquisition("pressure", "run", "0", 0, True),
                               100000, 1, unit="Pa", state_time_s=0)
        state = OscillatorState.from_navigation(first.state, 0, 0)
        p = tracker.extend_receiver_clock(np.diag([9e-14, 1e-16]))
        bank = DopplerTracker(tracker, [o.transmitter_key for o in orbit_list], np.eye(8)*(3e-10)**2,
                               gate=NisGate(confidence=0.9999))
        rng, time, accepted, missing_links = np.random.default_rng(550+int(np.linalg.norm(velocity))), 0.0, 0, 0
        tx_errors = {o.transmitter_key: rng.normal()*3e-10 for o in orbit_list}
        initial_velocity_error = np.linalg.norm(state.velocity_e-velocity)
        for i in range(30):
            dt = (0.15, 0.25, 0.2)[i%3]
            midpoint_r = ORIGIN+np.array(velocity)*(time+dt/2)
            imu = ImuSample(-earth.effective_gravity(midpoint_r)+2*np.cross(earth.omega_e, velocity), earth.omega_e)
            prediction = predict_with_covariance(state, p, imu, dt, clock_noise())
            tracker.transport_prediction(prediction, dt)
            state, p, time = prediction.state, prediction.covariance, time+dt
            truth = OscillatorState(ORIGIN+np.array(velocity)*time, velocity, [1, 0, 0, 0],
                                    np.zeros(3), np.zeros(3), truth_initial.frequency_offset+truth_initial.frequency_drift*time,
                                    truth_initial.frequency_drift)
            sats = tuple(o.at(time) for o in orbit_list)
            batch = simulate_epoch(truth, sats, np.eye(8)*0.01, rng, timestamp_s=time, epoch_id="run",
                                    dropout_probability=0.2, minimum_elevation_rad=0.1,
                                    lever_arm_b_m=[0]*3, gyro_measurement_b_radps=earth.omega_e, transmitter_errors=tx_errors)
            model = None if batch is None else DopplerModel(batch.satellites, timestamp_s=time, lever_arm_b_m=[0]*3)
            correction = bank.update(state, p, batch, model, state_time_s=time)
            accepted += int(correction.accepted)
            missing_links += 8 if batch is None else len(batch.dropped_ids)
            state, p = correction.state, correction.covariance
            if i%3 == 0:
                height = UP@(truth.position_e-ORIGIN)
                pressure = tracker.model.law.pressure(height, 100000)
                correction = tracker.update(state, p, Acquisition("pressure", "run", str(i+1), time, True),
                                             pressure, 1, unit="Pa", state_time_s=time)
                state, p = correction.state, correction.covariance
        error_v = np.linalg.norm(state.velocity_e-velocity)
        error_y = abs(state.frequency_offset-truth.frequency_offset)
        error_d = abs(state.frequency_drift-truth.frequency_drift)
        self.assertGreater(accepted, 20)
        self.assertGreater(missing_links, 0)
        self.assertLess(error_v, initial_velocity_error*0.6)
        self.assertLess(error_y, 2e-9)
        self.assertLess(error_d, 1e-9)
        self.assertGreater(np.linalg.norm(tracker.cross[15:, :2]), 0)
        self.assertGreaterEqual(np.linalg.eigvalsh(p)[0], -1e-18)
        print(f"\nSynthetic {'stationary' if np.linalg.norm(velocity)==0 else 'moving'}: "
              f"duration={time:.2f}s, accepted={accepted}/30, dropped_links={missing_links}, "
              f"velocity_error={error_v:.6f}m/s, offset_error={error_y:.6g}, drift_error={error_d:.6g}/s; "
              f"position_error={np.linalg.norm(state.position_e-truth.position_e):.6f}m (not an accuracy claim)")

    def test_stationary_receiver(self):
        self.run_scenario(np.zeros(3))

    def test_moving_receiver(self):
        self.run_scenario(np.array([12.0, -3.0, 1.0]))


if __name__ == "__main__":
    unittest.main()
