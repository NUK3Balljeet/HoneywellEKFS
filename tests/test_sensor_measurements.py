"""Sensor model fixtures are synthetic; no calibration is inferred from CSVs."""

from pathlib import Path
import sys
import unittest

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))

from honeywell_nav import EarthModel, ImuSample, NominalState
from honeywell_nav.covariance import predict_with_covariance
from honeywell_nav.frames import geodetic_to_ecef, ned_to_ecef
from honeywell_nav.measurement_update import CorrectionEngine, NisGate, inject_error
from honeywell_nav.process_noise import (NoiseDensity, ProcessNoise, ACCEL_UNIT, GYRO_UNIT,
                                        ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT)
from honeywell_nav.quaternion import exp, rotation_matrix
from honeywell_nav.sensor_measurements.common import Acquisition
from honeywell_nav.sensor_measurements.magnetic import (
    LocalMagneticReference, MagneticCalibration, MagneticChecks, MagnetometerModel)
from honeywell_nav.sensor_measurements.barometric import (
    BarometerModel, BarometerTracker, PressureAltitudeLaw, PressureChecks, PressureReference)


ORIGIN = geodetic_to_ecef(0.8, -1.6, 250)
UP = -ned_to_ecef(0.8, -1.6)[:, 2]


def stamp(k=1, time=0.0, fresh=True, source="synthetic"):
    return Acquisition(source, "boot0", str(k), time, fresh)


def mag_model(gradient=None, calibration=None):
    reference = LocalMagneticReference.from_ned(
        0.8, -1.6, 250, [22e-6, 3e-6, 43e-6],
        gradient_t_per_m=np.zeros((3, 3)) if gradient is None else gradient,
        radius_m=1000, valid_from_s=0, valid_to_s=100,
        provenance="synthetic known NED field; not a surveyed Minnesota field")
    if calibration is None:
        calibration = MagneticCalibration(np.eye(3), np.zeros(3), np.eye(3), "synthetic known ideal sensor")
    return MagnetometerModel(reference, calibration, MagneticChecks(10e-6, 100e-6, 5e-6))


def baro_model(ref_var=0):
    reference = PressureReference(100000, ref_var, ORIGIN, UP, 250,
                                  "synthetic ellipsoid-height tangent datum", 1000,
                                  "independent synthetic pressure reference")
    return BarometerModel(reference, PressureChecks(50000, 110000))


def base_state(q=None):
    return NominalState(ORIGIN, np.zeros(3), [1, 0, 0, 0] if q is None else q)


class MagneticTests(unittest.TestCase):
    def test_ned_ecef_and_known_orientations(self):
        model = mag_model()
        expected_ecef = ned_to_ecef(0.8, -1.6)@np.array([22e-6, 3e-6, 43e-6])
        assert_allclose(model.reference.field_e_t, expected_ecef, atol=1e-20)
        for phi in ([0, 0, 0], [0, 0, np.pi/2], [0.4, -0.3, 0.2]):
            prediction = model.predict(base_state(exp(phi)), 0)
            expected = Rotation.from_rotvec(phi).inv().apply(expected_ecef)
            assert_allclose(prediction.value, expected, atol=2e-20)
            self.assertEqual(prediction.units, ("T",)*3)

    def test_full_magnetic_jacobian_finite_differences(self):
        gradient = np.diag([1.0, -0.4, -0.6])*1e-12  # synthetic trace-free spatial field
        model = mag_model(gradient)
        state = base_state(exp([0.3, -0.4, 0.1]))
        h = model.predict(state, 0).jacobian
        for factor in (1.0, 0.3, 0.1):
            steps = np.r_[np.full(3, 1.0), np.full(12, 1e-4)]*factor
            numerical = np.column_stack([
                (model.predict(inject_error(state, np.eye(15)[i]*step), 0).value
                 - model.predict(inject_error(state, -np.eye(15)[i]*step), 0).value)/(2*step)
                for i, step in enumerate(steps)])
            assert_allclose(numerical, h, atol=2e-13, rtol=5e-7)

    def test_hard_soft_iron_mounting_and_covariance_transform(self):
        c = Rotation.from_rotvec([0.2, -0.1, 0.7]).as_matrix()
        soft = np.array([[1.1, 0.04, 0], [0.02, 0.9, -0.03], [0, 0.01, 1.02]])
        hard = np.array([8e-6, -4e-6, 2e-6])
        cal = MagneticCalibration(c, hard, soft, "synthetic known C and calibration matrix")
        desired = np.array([20e-6, -30e-6, 10e-6])
        raw = np.linalg.solve(soft, c.T@desired)+hard
        raw_r = np.diag([1e-14, 2e-14, 3e-14])
        actual, covariance = cal.calibrate(raw, raw_r)
        assert_allclose(actual, desired, atol=1e-20)
        assert_allclose(covariance, c@soft@raw_r@soft.T@c.T, atol=1e-29)

    def test_magnitude_external_interference_and_directional_nis(self):
        model, state = mag_model(), base_state()
        truth = model.predict(state, 0).value
        raw_r = np.eye(3)*(0.1e-6)**2
        engine = CorrectionEngine()
        magnitude = model.prepare(state, stamp(), truth*1.5, raw_r, unit="T")
        self.assertFalse(magnitude.valid)
        external = model.prepare(state, stamp(2), truth, raw_r, unit="T", interference_detected=True)
        self.assertFalse(external.valid)
        # Same norm can pass magnitude checks; NIS must reject wrong direction.
        direction = model.prepare(state, stamp(3), -truth, raw_r, unit="T")
        self.assertTrue(direction.valid)
        result = engine.update(state, np.eye(15)*1e-6, direction,
                               lambda x: model.predict(x, 0), state_time_s=0)
        self.assertEqual(result.reason, "nis_rejected")

    def test_magnetic_missing_nonfinite_stale_cache_and_duplicate(self):
        model, state = mag_model(), base_state()
        field = model.predict(state, 0).value
        r = np.eye(3)*1e-14
        for vector in (None, [np.nan, 0, 0]):
            self.assertFalse(model.prepare(state, stamp(), vector, r, unit="T").valid)
        self.assertFalse(model.prepare(state, stamp(fresh=False), field, r, unit="T").valid)
        engine = CorrectionEngine()
        measurement = model.prepare(state, stamp(), field, r, unit="T")
        first = engine.update(state, np.eye(15)*0.01, measurement, lambda x: model.predict(x, 0), state_time_s=0)
        repeat = engine.update(first.state, first.covariance, measurement, lambda x: model.predict(x, 0), state_time_s=0)
        self.assertEqual(repeat.reason, "duplicate")
        delayed = model.prepare(state, stamp(3), field, r, unit="T")
        skipped = engine.update(state, np.eye(15), delayed, lambda x: model.predict(x, 0), state_time_s=0.1)
        self.assertEqual(skipped.reason, "timestamp_mismatch")

    def test_reference_domain_epoch_and_calibration_validation(self):
        model, state = mag_model(), base_state()
        with self.assertRaises(ValueError):
            model.predict(state, 101)
        far = NominalState(ORIGIN+UP*1001, [0, 0, 0], [1, 0, 0, 0])
        with self.assertRaises(ValueError):
            model.predict(far, 0)
        for c, s, text in ((np.diag([1, 1, -1]), np.eye(3), "synthetic"),
                            (np.eye(3), np.zeros((3, 3)), "synthetic"),
                            (np.eye(3), np.eye(3), "")):
            with self.assertRaises(ValueError):
                MagneticCalibration(c, [0, 0, 0], s, text)
        with self.assertRaises(ValueError):
            model.prepare(state, stamp(), [20, 30, 40], np.eye(3), unit="uT")

    def test_vector_alone_has_unobservable_rotation_about_field(self):
        model, state = mag_model(), base_state(exp([0.1, -0.2, 0.3]))
        prediction = model.predict(state, 0)
        htheta = prediction.jacobian[:, 6:9]
        assert_allclose(htheta@prediction.value, 0, atol=2e-25)
        self.assertEqual(np.linalg.matrix_rank(htheta), 2)


class BarometricTests(unittest.TestCase):
    def test_pressure_altitude_values_inverse_and_units(self):
        model = baro_model()
        law = model.law
        self.assertEqual(law.evaluate(100000, 100000)[0], 0)
        self.assertGreater(law.evaluate(99000, 100000)[0], 0)
        self.assertLess(law.evaluate(101000, 100000)[0], 0)
        for height in (-100, 0, 25, 300):
            pressure = law.pressure(height, 100000)
            self.assertAlmostEqual(law.evaluate(pressure, 100000)[0], height, places=10)
        measurement, _ = model.prepare(stamp(), 99000, 1, unit="Pa")
        self.assertEqual(measurement.units, ("m",))
        self.assertAlmostEqual(measurement.value[0], 250+44330*(1-(99000/100000)**0.1903), places=10)
        with self.assertRaises(ValueError):
            model.prepare(stamp(), 1000, 1, unit="hPa")

    def test_pressure_and_reference_sensitivities_numerical(self):
        law = PressureAltitudeLaw()
        p, p0 = 98765, 100000
        _, dp, dp0 = law.evaluate(p, p0)
        for step in (1.0, 0.1, 0.01):
            np_dp = (law.evaluate(p+step, p0)[0]-law.evaluate(p-step, p0)[0])/(2*step)
            np_dp0 = (law.evaluate(p, p0+step)[0]-law.evaluate(p, p0-step)[0])/(2*step)
            self.assertAlmostEqual(np_dp, dp, delta=1e-9)
            self.assertAlmostEqual(np_dp0, dp0, delta=1e-9)

    def test_navigation_altitude_jacobian_full_finite_difference(self):
        model = baro_model()
        state = base_state(exp([0.3, 0.1, -0.2]))
        expected = model.predict(state).jacobian
        for step in (1.0, 0.1, 0.01):
            numerical = np.column_stack([
                (model.predict(inject_error(state, np.eye(15)[i]*step)).value
                 - model.predict(inject_error(state, -np.eye(15)[i]*step)).value)/(2*step)
                for i in range(15)])
            assert_allclose(numerical, expected, atol=4e-8, rtol=2e-7)

    def test_shared_reference_sign_against_true_reference_perturbation(self):
        law, p, p0 = PressureAltitudeLaw(), 99000, 100000
        _, _, dp0 = law.evaluate(p, p0)
        for error in (-0.1, 0.1):
            # z uses nominal p0; true physical height uses actual p0+error.
            computed_minus_true = law.evaluate(p, p0)[0]-law.evaluate(p, p0+error)[0]
            self.assertAlmostEqual(computed_minus_true, -dp0*error, delta=1e-8)

    def test_reference_uncertainty_and_bias_innovation_covariance(self):
        p = np.eye(15)
        model = baro_model(ref_var=25)
        tracker = BarometerTracker(model, p, timestamp_s=0, bias_variance_m2=4)
        _, dp, dp0 = model.law.evaluate(100000, 100000)
        result = tracker.update(base_state(), p, stamp(), 100000, 1, unit="Pa", state_time_s=0)
        expected_s = 1+dp*dp+dp0*dp0*25+4
        self.assertAlmostEqual(result.innovation_covariance[0, 0], expected_s, places=13)
        self.assertAlmostEqual(result.gain[:, 0]@np.r_[UP, np.zeros(12)], 1/expected_s, places=12)

    def test_common_reference_not_averaged_away(self):
        model = baro_model(ref_var=400)
        p = np.eye(15)*1e-4
        p[:3, :3] = 100*np.outer(UP, UP)+1e-4*(np.eye(3)-np.outer(UP, UP))
        tracker = BarometerTracker(model, p, timestamp_s=0)
        state = base_state()
        _, dp, dp0 = model.law.evaluate(100000, 100000)
        shared_var = dp0**2*400
        for i in range(100):
            result = tracker.update(state, p, stamp(i), 100000, 1, unit="Pa", state_time_s=0)
            state, p = result.state, result.covariance
        # Independent scalar Schmidt recurrence, keeping the nuisance covariance
        # fixed as specified. Schmidt is conservative relative to a full joint
        # optimal estimator that also updates the nuisance mean/covariance.
        expected, cross = 100.0, 0.0
        c, reference_var, independent_var = -dp0, 400.0, dp**2
        for _ in range(100):
            innovation_var = expected+2*cross*c+c*c*reference_var+independent_var
            numerator = expected+cross*c
            gain = numerator/innovation_var
            expected, cross = expected-numerator*numerator/innovation_var, cross-gain*(cross+c*reference_var)
        effective = shared_var+dp**2/100
        joint_optimal_lower_bound = 100*effective/(100+effective)
        self.assertAlmostEqual(UP@p[:3, :3]@UP, expected, delta=2e-9)
        self.assertGreaterEqual(expected, joint_optimal_lower_bound-1e-9)
        self.assertGreater(UP@p[:3, :3]@UP, shared_var*0.9)
        assert_allclose(tracker.nuisance[0, 0], 400, atol=1e-10)

    def test_known_reference_matches_standard_engine(self):
        model = baro_model()
        state = NominalState(ORIGIN+UP*0.3, [0, 0, 0], [1, 0, 0, 0])
        p = np.eye(15)
        tracker = BarometerTracker(model, p, timestamp_s=0)
        acquisition = stamp()
        m, _ = model.prepare(acquisition, 100000, 1, unit="Pa")
        ordinary = CorrectionEngine().update(state, p, m, model.predict, state_time_s=0)
        schmidt = tracker.update(state, p, acquisition, 100000, 1, unit="Pa", state_time_s=0)
        assert_allclose(schmidt.state.as_vector(), ordinary.state.as_vector(), atol=0)
        assert_allclose(schmidt.covariance, ordinary.covariance, atol=3e-16)

    def test_cached_duplicate_identical_fresh_and_delayed(self):
        model, state, p = baro_model(), base_state(), np.eye(15)
        tracker = BarometerTracker(model, p, timestamp_s=0)
        first = tracker.update(state, p, stamp(1), 100000, 1, unit="Pa", state_time_s=0)
        repeat = tracker.update(first.state, first.covariance, stamp(1), 100000, 1, unit="Pa", state_time_s=0)
        self.assertEqual(repeat.reason, "duplicate")
        assert_allclose(repeat.covariance, first.covariance, atol=0)
        cached = tracker.update(first.state, first.covariance, stamp(2, fresh=False), 100000, 1, unit="Pa", state_time_s=0)
        self.assertIn("not_a_fresh", cached.reason)
        delayed = tracker.update(first.state, first.covariance, stamp(3, time=-1), 100000, 1, unit="Pa", state_time_s=0)
        self.assertEqual(delayed.reason, "timestamp_mismatch")
        fresh = tracker.update(first.state, first.covariance, stamp(4), 100000, 1, unit="Pa", state_time_s=0)
        self.assertTrue(fresh.accepted)

    def test_invalid_missing_pressure_and_variances(self):
        model = baro_model()
        for i, value in enumerate((None, 0, -1, np.nan, np.inf, 1000, 120000)):
            state, p = base_state(), np.eye(15)
            tracker = BarometerTracker(model, p, timestamp_s=0)
            result = tracker.update(state, p, stamp(i), value, 1, unit="Pa", state_time_s=0)
            self.assertFalse(result.accepted)
            assert_allclose(result.covariance, p, atol=0)
        for v in (-1, np.nan, np.inf):
            with self.assertRaises(ValueError):
                model.prepare(stamp(), 100000, v, unit="Pa")

    def test_nis_rejection_height_domain_and_bias_mean(self):
        model, p = baro_model(), np.eye(15)
        state = base_state()
        tracker = BarometerTracker(model, p, timestamp_s=0)
        outlier = tracker.update(state, p, stamp(), 99000, 1, unit="Pa", state_time_s=0)
        self.assertEqual(outlier.reason, "nis_rejected")
        far = NominalState(ORIGIN+UP*1100, [0, 0, 0], [1, 0, 0, 0])
        invalid = tracker.update(far, p, stamp(2), 100000, 1, unit="Pa", state_time_s=0)
        self.assertIn("outside_barometric", invalid.reason)
        with_bias = BarometerTracker(model, p, timestamp_s=0, bias_mean_m=1)
        pressure = model.law.pressure(1, 100000)
        accepted = with_bias.update(state, p, stamp(), pressure, 1, unit="Pa", state_time_s=0)
        assert_allclose(accepted.innovation, 0, atol=2e-12)

    def test_bias_random_walk_and_required_covariance_transport(self):
        model, p = baro_model(25), np.eye(15)
        tracker = BarometerTracker(model, p, timestamp_s=0, bias_variance_m2=2, bias_rw_m_per_sqrt_s=0.3)
        process = ProcessNoise(*[NoiseDensity(0, u) for u in
                                 (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT)])
        prediction = predict_with_covariance(base_state(), p, ImuSample([0, 0, 0], [0, 0, 0]), 0.1, process)
        with self.assertRaises(ValueError):
            tracker.update(prediction.state, prediction.covariance, stamp(time=0.1), 100000, 1,
                           unit="Pa", state_time_s=0.1)
        tracker.transport_prediction(prediction, 0.1)
        self.assertAlmostEqual(tracker.nuisance[1, 1], 2+0.3**2*0.1, places=14)
        accepted = tracker.update(prediction.state, prediction.covariance, stamp(time=0.1), 100000, 1,
                                  unit="Pa", state_time_s=0.1)
        self.assertTrue(accepted.accepted)


class SyntheticFusionTests(unittest.TestCase):
    def test_end_to_end_stationary_imu_magnetic_baro_corrections(self):
        # Noise-free truth, uncertain initial pose: regression of mechanics,
        # NOT Monte Carlo consistency or experimental accuracy.
        earth, magnetic, baro = EarthModel(), mag_model(), baro_model(4)
        truth = base_state(exp([0.2, -0.1, 0.3]))
        # Perturb about ECEF up (heading-like rotation) and vertical position.
        rotation = rotation_matrix(truth.quaternion_eb)
        delta = np.zeros(15)
        delta[:3] = UP*0.8
        delta[6:9] = rotation.T@UP*0.04
        state = inject_error(truth, delta)
        p = np.diag([4.0]*3+[0.02]*3+[0.04]*3+[1e-5]*3+[1e-7]*3)
        tracker = BarometerTracker(baro, p, timestamp_s=0)
        engine = CorrectionEngine(gate=NisGate(confidence=0.999))
        noise = ProcessNoise(*[NoiseDensity(v, u) for v, u in zip(
            (0.002, 0.0001, 0.00001, 0.000001),
            (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT))])
        imu = ImuSample(-rotation.T@earth.effective_gravity(truth.position_e), rotation.T@earth.omega_e)
        truth_field = magnetic.predict(truth, 0).value
        initial_alt_error = abs(UP@(state.position_e-truth.position_e))
        initial_field_error = np.linalg.norm(magnetic.predict(state, 0).value-truth_field)
        for i in range(1, 21):
            t = i*0.02
            prediction = predict_with_covariance(state, p, imu, 0.02, noise)
            tracker.transport_prediction(prediction, 0.02)
            state, p = prediction.state, prediction.covariance
            acquisition = stamp(i, t, source="synthetic-magnetometer")
            observation = magnetic.prepare(state, acquisition, truth_field, np.eye(3)*(0.2e-6)**2, unit="T")
            h = magnetic.predict(state, t).jacobian
            correction = engine.update(state, p, observation, lambda x: magnetic.predict(x, t), state_time_s=t)
            self.assertTrue(correction.accepted)
            tracker.transport_navigation_correction(correction, h, observation.covariance)
            state, p = correction.state, correction.covariance
            corrected = tracker.update(state, p, stamp(i, t, source="synthetic-barometer"),
                                       100000, 1, unit="Pa", state_time_s=t)
            self.assertTrue(corrected.accepted)
            state, p = corrected.state, corrected.covariance
        altitude_error = abs(UP@(state.position_e-truth.position_e))
        field_error = np.linalg.norm(magnetic.predict(state, t).value-truth_field)
        self.assertLess(altitude_error, initial_alt_error*0.2)
        self.assertLess(field_error, initial_field_error*0.1)
        self.assertAlmostEqual(np.linalg.norm(state.quaternion_eb), 1, places=14)
        self.assertGreater(np.linalg.eigvalsh(p)[0], 0)
        print(f"\nSynthetic fusion: initial/final vertical error={initial_alt_error:.6f}/{altitude_error:.6f} m; "
              f"magnetic residual={initial_field_error:.6g}/{field_error:.6g} T; duration={t:.2f} s")


if __name__ == "__main__":
    unittest.main()
