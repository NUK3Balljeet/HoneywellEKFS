"""Synthetic sensor-independent updates; no real observation integrations."""

from pathlib import Path
import sys
import unittest
import warnings

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation
from scipy.stats import chi2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from honeywell_nav import NominalState
from honeywell_nav.measurement_update import (
    CorrectionEngine, InvalidInnovationCovariance, Measurement, MeasurementPrediction,
    NisGate, correct, inject_error, reset_jacobian, right_jacobian,
)
from honeywell_nav.quaternion import exp, multiply, rotation_matrix


def euclidean(state):
    """Map additive nominal coordinates into error-column positions, excluding q."""
    return np.r_[state.position_e, state.velocity_e, np.zeros(3),
                 state.accel_bias_b, state.gyro_bias_b]


def linear_model(h, units):
    h = np.atleast_2d(h)
    if np.any(h[:, 6:9] != 0):
        raise ValueError("test linear model handles additive coordinates only")
    return lambda state: MeasurementPrediction(h @ euclidean(state), h, units)


def observation(z, r, units="m", key="test:0:1", time=3.0):
    return Measurement(z, r, units, key, time)


class InjectionResetTests(unittest.TestCase):
    def setUp(self):
        self.state = NominalState([6378137, -200, 500], [2, -3, 4], exp([0.3, -0.6, 0.2]),
                                  [0.01, 0.02, -0.03], [0.001, -0.002, 0.003])

    def test_all_additive_groups_and_right_multiplication(self):
        delta = np.array([1, 2, -3, 0.1, -0.2, 0.3, 0.2, -0.1, 0.15,
                          0.02, -0.01, 0.03, 0.001, 0.002, -0.003])
        old = self.state.as_vector()
        result = inject_error(self.state, delta)
        assert_allclose(result.position_e, self.state.position_e+delta[:3], atol=0)
        assert_allclose(result.velocity_e, self.state.velocity_e+delta[3:6], atol=0)
        assert_allclose(result.accel_bias_b, self.state.accel_bias_b+delta[9:12], atol=0)
        assert_allclose(result.gyro_bias_b, self.state.gyro_bias_b+delta[12:15], atol=0)
        independent = Rotation.from_matrix(rotation_matrix(self.state.quaternion_eb))*Rotation.from_rotvec(delta[6:9])
        assert_allclose(rotation_matrix(result.quaternion_eb), independent.as_matrix(), atol=5e-16)
        self.assertAlmostEqual(np.linalg.norm(result.quaternion_eb), 1.0, places=15)
        assert_allclose(self.state.as_vector(), old, atol=0)

    def test_full_reset_jacobian_independent_numerical_derivative(self):
        rng = np.random.default_rng(171)
        for attitude in ([0, 0, 0], [1e-9, -2e-9, 3e-9], [0.8, -0.4, 0.2], [2.0, 0.2, -0.7]):
            delta = rng.normal(size=15)*0.1
            delta[6:9] = attitude

            def reset_map(old_error):
                new_attitude = (Rotation.from_rotvec(-delta[6:9]) *
                                Rotation.from_rotvec(old_error[6:9])).as_rotvec()
                return np.r_[old_error[:6]-delta[:6], new_attitude,
                             old_error[9:]-delta[9:]]

            assert_allclose(reset_map(delta), 0, atol=3e-16)
            for step in (1e-4, 1e-5, 1e-6):
                numerical = np.column_stack([
                    (reset_map(delta+np.eye(15)[i]*step)-reset_map(delta-np.eye(15)[i]*step))/(2*step)
                    for i in range(15)])
                assert_allclose(numerical, reset_jacobian(delta), atol=3e-9, rtol=2e-8)

    def test_small_angle_reset_and_exact_finite_angle(self):
        angle = np.array([1e-7, -2e-7, 3e-7])
        x, y, z = angle
        skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        assert_allclose(right_jacobian(angle), np.eye(3)-0.5*skew, atol=3e-14)
        exact = right_jacobian([0, 0, 1.0])
        assert_allclose(exact, [[np.sin(1), 1-np.cos(1), 0],
                                [-(1-np.cos(1)), np.sin(1), 0], [0, 0, 1]], atol=2e-16)
        assert_allclose(right_jacobian([0, 0, 0]), np.eye(3), atol=0)

    def test_invalid_injection_and_reset_inputs(self):
        for bad in (np.zeros(14), np.full(15, np.nan)):
            with self.assertRaises(ValueError):
                inject_error(self.state, bad)
            with self.assertRaises(ValueError):
                reset_jacobian(bad)
        d = np.zeros(15)
        d[6] = np.pi
        with self.assertRaises(ValueError):
            inject_error(self.state, d)


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.state = NominalState([6378137, -200, 500], [2, -3, 4], exp([0.3, -0.6, 0.2]))
        self.p = np.diag(np.linspace(0.1, 1.5, 15))

    def test_scalar_linear_update_closed_form_and_zero_error_mean(self):
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0]+0.3, 0.2)
        result = correct(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3.0)
        gain = 0.1/(0.1+0.2)
        self.assertTrue(result.accepted)
        assert_allclose(result.innovation, [0.3], atol=2e-10)
        assert_allclose(result.innovation_covariance, [[0.3]], atol=1e-16)
        assert_allclose(result.gain[0], gain, atol=1e-16)
        assert_allclose(result.state.position_e[0]-self.state.position_e[0], gain*0.3, atol=5e-10)
        self.assertAlmostEqual(result.covariance[0, 0], 0.1*0.2/0.3, places=15)
        assert_allclose(result.error_mean.as_vector(), 0, atol=0)
        assert_allclose(result.reset, np.eye(15), atol=0)
        self.assertAlmostEqual(result.nis, 0.3, places=8)

    def test_correlated_vector_update_matches_linear_reference(self):
        rng = np.random.default_rng(52)
        h = rng.normal(size=(3, 15))*0.2
        h[:, 6:9] = 0
        units = ("m", "m/s", "1")
        r = np.array([[0.2, 0.04, -0.01], [0.04, 0.3, 0.02], [-0.01, 0.02, 0.1]])
        a = rng.normal(size=(15, 15))*0.05
        p = a @ a.T+np.eye(15)*0.05
        residual = np.array([0.04, -0.02, 0.03])
        z = h @ euclidean(self.state)+residual
        obs = observation(z, r, units)
        result = correct(self.state, p, obs, linear_model(h, units), state_time_s=3, gate=None)
        actual_residual = z-h @ euclidean(self.state)
        s = h@p@h.T+r
        gain = np.linalg.solve(s, h@p).T
        delta = gain @ actual_residual
        joseph_a = np.eye(15)-gain @ h
        joseph = joseph_a @ p @ joseph_a.T+gain @ r @ gain.T
        reset = reset_jacobian(delta)
        assert_allclose(result.gain, gain, atol=2e-16)
        assert_allclose(result.injected_error.as_vector(), delta, atol=2e-17)
        assert_allclose(result.state.as_vector(), inject_error(self.state, delta).as_vector(), atol=1e-16)
        assert_allclose(result.covariance, reset @ joseph @ reset.T, atol=6e-17)
        self.assertFalse(np.allclose(result.reset[6:9, 6:9], np.eye(3)))

    def test_attitude_update_normalizes_and_transforms_cross_covariance(self):
        h = np.zeros((3, 15))
        h[:, 6:9] = np.eye(3)
        p = self.p.copy()
        p[0, 6] = p[6, 0] = 0.04
        obs = observation([0.2, -0.1, 0.15], np.eye(3)*0.1, ("rad",)*3)
        # Toy local attitude error measurement about the current nominal pose.
        model = lambda state: MeasurementPrediction(np.zeros(3), h, ("rad",)*3)
        result = correct(self.state, p, obs, model, state_time_s=3, gate=None)
        theta = result.injected_error.attitude_b
        expected = rotation_matrix(self.state.quaternion_eb) @ Rotation.from_rotvec(theta).as_matrix()
        assert_allclose(rotation_matrix(result.state.quaternion_eb), expected, atol=4e-16)
        self.assertAlmostEqual(np.linalg.norm(result.state.quaternion_eb), 1, places=15)
        gain = np.linalg.solve(h@p@h.T+obs.covariance, h@p).T
        a = np.eye(15)-gain@h
        before_reset = a@p@a.T+gain@obs.covariance@gain.T
        jr = right_jacobian(theta)
        assert_allclose(result.covariance[:3, 6:9], before_reset[:3, 6:9]@jr.T, atol=1e-17)
        assert_allclose(result.error_mean.as_vector(), 0, atol=0)

    def test_joseph_symmetry_and_psd_ill_scaled_observation(self):
        h = np.zeros((2, 15))
        h[0, 0], h[1, 3] = 1, 1
        obs = observation(h@euclidean(self.state)+[0.1, 0.02], np.diag([1e-12, 1e-8]), ("m", "m/s"))
        result = correct(self.state, self.p, obs, linear_model(h, obs.units), state_time_s=3)
        assert_allclose(result.covariance, result.covariance.T, atol=0)
        self.assertGreaterEqual(np.linalg.eigvalsh(result.covariance)[0], 0)
        self.assertGreater(result.covariance[0, 0], 0)
        self.assertLess(result.covariance[0, 0], 1.01e-12)

    def test_nis_outlier_gate_returns_unchanged_state_covariance(self):
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0]+100, 0.2)
        result = correct(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "nis_rejected")
        self.assertGreater(result.nis, result.gate_threshold)
        assert_allclose(result.state.as_vector(), self.state.as_vector(), atol=0)
        assert_allclose(result.covariance, self.p, atol=0)
        assert_allclose(result.error_mean.as_vector(), 0, atol=0)
        assert_allclose(result.injected_error.as_vector(), 0, atol=0)
        self.assertIn(obs.observation_id, result.seen_observation_ids)

    def test_gate_dimension_direct_limit_and_disabling(self):
        self.assertAlmostEqual(NisGate(confidence=0.95).limit(1), 3.841458820694124, places=12)
        self.assertAlmostEqual(NisGate(confidence=0.95).limit(3), 7.814727903251179, places=12)
        self.assertEqual(NisGate(threshold=4).limit(2), 4)
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0]+1, 0.2)
        model = linear_model(h, "m")
        rejected = correct(self.state, self.p, obs, model, state_time_s=3, gate=NisGate(threshold=1))
        accepted = correct(self.state, self.p, obs, model, state_time_s=3, gate=None)
        self.assertFalse(rejected.accepted)
        self.assertTrue(accepted.accepted)
        self.assertIsNone(accepted.gate_threshold)

    def test_joint_vector_gate_not_per_component(self):
        h = np.zeros((2, 15))
        h[:, :2] = np.eye(2)
        obs = observation(self.state.position_e[:2]+[0.6, 0.6], np.eye(2)*0.1, ("m", "m"))
        result = correct(self.state, self.p, obs, linear_model(h, obs.units), state_time_s=3,
                         gate=NisGate(threshold=2))
        self.assertGreater(result.nis, 2)
        self.assertFalse(result.accepted)

    def test_missing_invalid_stale_and_duplicate_do_not_evaluate_model(self):
        def must_not_run(state):
            self.fail("skipped observation evaluated the model")
        engine = CorrectionEngine()
        missing = engine.update(self.state, self.p, None, must_not_run, state_time_s=3)
        self.assertEqual(missing.reason, "missing")
        invalid = Measurement(None, None, "m", "invalid", 3, valid=False, invalid_reason="no acquisition")
        invalid_result = engine.update(self.state, self.p, invalid, must_not_run, state_time_s=3)
        self.assertEqual(invalid_result.reason, "invalid: no acquisition")
        stale = observation(1, 1, key="stale", time=2.0)
        result = engine.update(self.state, self.p, stale, must_not_run, state_time_s=3)
        self.assertEqual(result.reason, "timestamp_mismatch")
        duplicate = engine.update(self.state, self.p, stale, must_not_run, state_time_s=3)
        self.assertEqual(duplicate.reason, "duplicate")
        for r in (missing, invalid_result, result, duplicate):
            assert_allclose(r.covariance, self.p, atol=0)
            assert_allclose(r.state.as_vector(), self.state.as_vector(), atol=0)

    def test_repeated_acquisition_does_not_reduce_covariance_twice(self):
        engine = CorrectionEngine()
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0]+0.3, 0.2)
        first = engine.update(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        second = engine.update(first.state, first.covariance, obs, linear_model(h, "m"), state_time_s=3)
        self.assertEqual(second.reason, "duplicate")
        assert_allclose(second.state.as_vector(), first.state.as_vector(), atol=0)
        assert_allclose(second.covariance, first.covariance, atol=0)
        # Distinct independent acquisitions with the same numerical value ARE
        # valid updates; identity is acquisition metadata, not value equality.
        another = observation(obs.value, obs.covariance, key="test:0:2")
        third = engine.update(second.state, second.covariance, another, linear_model(h, "m"), state_time_s=3)
        self.assertTrue(third.accepted)
        self.assertAlmostEqual(third.covariance[0, 0], 1/(1/0.1+2/0.2), places=15)

    def test_gated_observation_is_not_retried(self):
        engine = CorrectionEngine()
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0]+100, 0.2)
        first = engine.update(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        self.assertEqual(first.reason, "nis_rejected")
        second = engine.update(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        self.assertEqual(second.reason, "duplicate")

    def test_sequential_batch_independent_linear_measurements(self):
        h = np.zeros((3, 15))
        h[0, [0, 3]], h[1, [1, 9]], h[2, [2, 12]] = [1, 0.2], [1, -0.4], [1, 0.5]
        units = ("m",)*3
        r = np.diag([0.2, 0.3, 0.4])
        z = h@euclidean(self.state)+[0.03, -0.05, 0.07]
        batch = correct(self.state, self.p, observation(z, r, units), linear_model(h, units),
                        state_time_s=3, gate=None)
        engine = CorrectionEngine(gate=None)
        state, p = self.state, self.p
        for i in range(3):
            result = engine.update(state, p, observation(z[i], r[i, i], key=f"seq:{i}"),
                                   linear_model(h[i], "m"), state_time_s=3)
            state, p = result.state, result.covariance
        assert_allclose(state.as_vector(), batch.state.as_vector(), atol=1e-10, rtol=0)
        assert_allclose(p, batch.covariance, atol=2e-16)

    def test_correlated_batch_equals_whitened_sequential(self):
        # Independent scalar updates require whitening correlated R and rotating
        # H/z by the same factor. Updating raw correlated rows is not equivalent.
        h = np.zeros((2, 15))
        h[:, :2] = [[1.0, 0.3], [-0.2, 1.0]]
        r = np.array([[0.2, 0.1], [0.1, 0.3]])
        z = h@euclidean(self.state)+[0.1, -0.05]
        batch = correct(self.state, self.p, observation(z, r, ("m",)*2), linear_model(h, ("m",)*2),
                        state_time_s=3, gate=None)
        chol = np.linalg.cholesky(r)
        hw, zw = np.linalg.solve(chol, h), np.linalg.solve(chol, z)
        engine = CorrectionEngine(gate=None)
        state, p = self.state, self.p
        for i in range(2):
            result = engine.update(state, p, observation(zw[i], 1.0, "1", key=f"white:{i}"),
                                   linear_model(hw[i], "1"), state_time_s=3)
            state, p = result.state, result.covariance
        assert_allclose(state.as_vector(), batch.state.as_vector(), atol=2e-9, rtol=0)
        assert_allclose(p, batch.covariance, atol=2e-16)

    def test_measurement_unit_rescaling_invariance(self):
        h = np.zeros((2, 15))
        h[:, :2] = np.eye(2)
        z, r = h@euclidean(self.state)+[0.1, -0.2], np.array([[0.2, 0.03], [0.03, 0.3]])
        base = correct(self.state, self.p, observation(z, r, ("m",)*2), linear_model(h, ("m",)*2),
                       state_time_s=3, gate=None)
        scale = np.diag([1e-8, 1e8])
        units = ("scaled-A", "scaled-B")
        changed = correct(self.state, self.p, observation(scale@z, scale@r@scale, units),
                          linear_model(scale@h, units), state_time_s=3, gate=None)
        assert_allclose(changed.state.as_vector(), base.state.as_vector(), atol=2e-9, rtol=0)
        assert_allclose(changed.covariance, base.covariance, atol=2e-16)
        self.assertAlmostEqual(changed.nis, base.nis, places=8)

    def test_invalid_singular_and_illconditioned_S(self):
        zero_p = np.zeros((15, 15))
        h = np.eye(15)[0]
        with self.assertRaises(InvalidInnovationCovariance):
            correct(self.state, zero_p, observation(0, 0), linear_model(h, "m"), state_time_s=3)
        repeated_h = np.vstack([h, h])
        with self.assertRaises(InvalidInnovationCovariance):
            correct(self.state, self.p, observation([0, 0], np.zeros((2, 2)), ("m",)*2),
                    linear_model(repeated_h, ("m",)*2), state_time_s=3)
        almost_singular = np.array([[1.0, 1-1e-13], [1-1e-13, 1]])
        with self.assertRaises(InvalidInnovationCovariance):
            correct(self.state, zero_p, observation([0, 0], almost_singular, ("m",)*2),
                    linear_model(repeated_h, ("m",)*2), state_time_s=3)

    def test_zero_measurement_noise_allowed_if_S_positive(self):
        h = np.eye(15)[0]
        obs = observation(self.state.position_e[0], 0)
        result = correct(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        self.assertTrue(result.accepted)
        self.assertEqual(result.covariance[0, 0], 0)
        self.assertGreaterEqual(np.linalg.eigvalsh(result.covariance)[0], 0)

    def test_randomized_joseph_reset_preserves_psd_with_cross_couplings(self):
        rng = np.random.default_rng(308)
        for m in (1, 2, 3, 5):
            for trial in range(4):
                factors = rng.normal(size=(15, 15))*0.03
                p = factors@factors.T+np.eye(15)*1e-4
                h = rng.normal(size=(m, 15))
                rf = rng.normal(size=(m, m))*0.1
                r = rf@rf.T+np.eye(m)*1e-4
                units = ("1",)*m
                model = lambda state: MeasurementPrediction(np.zeros(m), h, units)
                result = correct(self.state, p, observation(rng.normal(size=m)*0.01, r, units),
                                 model, state_time_s=3, gate=None)
                self.assertTrue(result.accepted)
                assert_allclose(result.covariance, result.covariance.T, atol=0)
                self.assertGreater(np.linalg.eigvalsh(result.covariance)[0], 0)
                # Reset must propagate cross-couplings, not just the attitude
                # diagonal. Validate the complete 15-by-15 covariance.
                a = np.eye(15)-result.gain@h
                prior_reset = a@p@a.T+result.gain@r@result.gain.T
                assert_allclose(result.covariance, result.reset@prior_reset@result.reset.T,
                                atol=2e-17, rtol=2e-14)

    def test_model_relinearized_at_latest_state(self):
        # Toy nonlinear h(vx)=vx²; this is NOT a particular sensor integration.
        visited = []
        def model(state):
            visited.append(state.velocity_e[0])
            h = np.zeros(15)
            h[3] = 2*state.velocity_e[0]
            return MeasurementPrediction(state.velocity_e[0]**2, h, "m^2/s^2")
        engine = CorrectionEngine(gate=None)
        first = engine.update(self.state, self.p, observation(4.5, 0.3, "m^2/s^2"), model, state_time_s=3)
        second = engine.update(first.state, first.covariance,
                               observation(4.6, 0.3, "m^2/s^2", key="other"), model, state_time_s=3)
        self.assertTrue(second.accepted)
        self.assertEqual(visited, [2, first.state.velocity_e[0]])
        self.assertNotEqual(visited[0], visited[1])

    def test_structural_errors_are_atomic_and_inputs_owned(self):
        h = np.eye(15)[0]
        engine = CorrectionEngine()
        state_before, p_before = self.state.as_vector(), self.p.copy()
        obs = observation(self.state.position_e[0], 0.2)
        with self.assertRaises(ValueError):
            engine.update(self.state, self.p, obs, linear_model(h, "rad"), state_time_s=3)
        self.assertEqual(engine.seen_observation_ids, frozenset())
        assert_allclose(self.state.as_vector(), state_before, atol=0)
        assert_allclose(self.p, p_before, atol=0)
        result = engine.update(self.state, self.p, obs, linear_model(h, "m"), state_time_s=3)
        result.covariance[0, 0] = 123
        assert_allclose(self.p, p_before, atol=0)
        with self.assertRaises(ValueError):
            obs.value[0] = 0

    def test_metadata_dimensions_nonfinite_and_configuration_validation(self):
        for kwargs in ({"value": np.nan}, {"covariance": -1.0}, {"units": ""},
                       {"units": ("m", "rad")}, {"observation_id": ""},
                       {"timestamp_s": np.inf}, {"valid": "yes"}, {"invalid_reason": "bad"}):
            args = dict(value=1, covariance=0.2, units="m", observation_id="x", timestamp_s=3)
            args.update(kwargs)
            with self.assertRaises((ValueError, TypeError)):
                Measurement(**args)
        with self.assertRaises(ValueError):
            Measurement(None, None, "m", "bad", 3, valid=False)
        for h in (np.zeros(16), np.full(15, np.nan), np.zeros((2, 15))):
            with self.assertRaises(ValueError):
                MeasurementPrediction(0, h, "m")
        for kwargs in ({}, {"confidence": 1}, {"confidence": np.nan}, {"threshold": -1},
                       {"threshold": np.inf}, {"confidence": 0.99, "threshold": 4}):
            with self.assertRaises(ValueError):
                NisGate(**kwargs)
        for kwargs in ({"state_time_s": np.nan}, {"time_tolerance_s": -1},
                       {"max_innovation_condition": np.inf}, {"max_innovation_condition": 0.5},
                       {"seen_observation_ids": ["x"]}):
            args = dict(state_time_s=3)
            args.update(kwargs)
            with self.assertRaises((ValueError, TypeError)):
                correct(self.state, self.p, None, lambda state: None, **args)


if __name__ == "__main__":
    unittest.main()
