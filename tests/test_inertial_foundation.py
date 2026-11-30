"""Synthetic analytical/reference checks; no hardware/data/measurement updates.

Run from repo root: python -B -m unittest discover -s tests -v
"""

from pathlib import Path
import sys
import unittest

import numpy as np
from numpy.testing import assert_allclose

# Permit testing a fresh checkout without network access or an editable install.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from honeywell_nav import EarthModel, ImuSample, NavigationError, NominalState, predict
from honeywell_nav.frames import WGS84_A, WGS84_F, geodetic_to_ecef, ned_to_ecef
from honeywell_nav.quaternion import exp, multiply, normalize, rotation_matrix


def skew(v):
    x, y, z = v
    return np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])


class QuaternionTests(unittest.TestCase):
    def test_positive_z_rotation_is_active_body_to_ecef(self):
        assert_allclose(rotation_matrix(exp([0, 0, np.pi/2])) @ [1, 0, 0],
                        [0, 1, 0], atol=3e-16)

    def test_hamilton_basis_and_noncommutativity(self):
        i, j = [0, 1, 0, 0], [0, 0, 1, 0]
        assert_allclose(multiply(i, j), [0, 0, 0, 1], atol=0)
        assert_allclose(multiply(j, i), [0, 0, 0, -1], atol=0)

    def test_rotation_composition_and_vector_sandwich(self):
        a, b = exp([0.3, -0.5, 0.1]), exp([-0.2, 0.1, 0.7])
        v = np.array([1.2, -0.7, 3.4])
        assert_allclose(rotation_matrix(multiply(a, b)),
                        rotation_matrix(a) @ rotation_matrix(b), atol=5e-16)
        conjugate = a * [1, -1, -1, -1]
        sandwich = multiply(multiply(a, np.r_[0, v]), conjugate)
        assert_allclose(sandwich[0], 0, atol=3e-16)
        assert_allclose(sandwich[1:], rotation_matrix(a) @ v, atol=1e-15)

    def test_normalization_and_double_cover(self):
        q = np.array([0.3, -0.4, 0.5, -0.7])
        for scale in (1e-300, 1.0, 1e300):
            assert_allclose(np.linalg.norm(normalize(q*scale)), 1, atol=2e-16)
        assert_allclose(rotation_matrix(q), rotation_matrix(-q), atol=0)
        with self.assertRaises(ValueError):
            normalize([0, 0, 0, 0])

    def test_exponential_zero_small_angle_and_pi(self):
        assert_allclose(exp([0, 0, 0]), [1, 0, 0, 0], atol=0)
        phi = np.array([1e-12, -2e-12, 3e-12])
        assert_allclose(exp(phi)[1:], phi/2, rtol=1e-15, atol=0)
        assert_allclose(rotation_matrix(exp([np.pi, 0, 0])),
                        np.diag([1, -1, -1]), atol=2e-16)

    def test_right_error_jacobian_by_central_difference(self):
        q, f = exp([0.5, -0.2, 0.7]), np.array([1.7, -2.1, 8.0])
        expected = -rotation_matrix(q) @ skew(f)
        for h in (1e-4, 1e-5, 1e-6):
            jac = np.column_stack([
                (rotation_matrix(multiply(q, exp(np.eye(3)[i]*h))) @ f -
                 rotation_matrix(multiply(q, exp(-np.eye(3)[i]*h))) @ f)/(2*h)
                for i in range(3)])
            assert_allclose(jac, expected, atol=2e-8, rtol=2e-8)

    def test_rotation_orthogonality_and_round_trip(self):
        rng = np.random.default_rng(921)
        for _ in range(30):
            r = rotation_matrix(exp(rng.normal(size=3)*3))
            v = rng.normal(size=3)
            assert_allclose(r.T @ r, np.eye(3), atol=2e-15)
            assert_allclose(np.linalg.det(r), 1, atol=2e-15)
            assert_allclose(r.T @ (r @ v), v, atol=3e-15)


class FrameAndStateTests(unittest.TestCase):
    def test_ecef_cardinal_positions(self):
        assert_allclose(geodetic_to_ecef(0, 0), [WGS84_A, 0, 0], atol=1e-9)
        assert_allclose(geodetic_to_ecef(0, np.pi/2), [0, WGS84_A, 0], atol=1e-9)
        assert_allclose(geodetic_to_ecef(np.pi/2, 0),
                        [0, 0, WGS84_A*(1-WGS84_F)], atol=1e-9)

    def test_ned_basis_and_geodetic_direction_finite_difference(self):
        # At Greenwich/equator: north=+z, east=+y, down=-x.
        assert_allclose(ned_to_ecef(0, 0), [[0, 0, -1], [0, 1, 0], [1, 0, 0]])
        for lat, lon in [(0.78, -1.62), (-0.4, 2.1), (np.pi/2, 0.5)]:
            r = ned_to_ecef(lat, lon)
            assert_allclose(r.T @ r, np.eye(3), atol=4e-16)
            assert_allclose(np.linalg.det(r), 1, atol=4e-16)
        lat, lon, h = 0.78, -1.62, 1e-6
        r = ned_to_ecef(lat, lon)
        north = geodetic_to_ecef(lat+h, lon)-geodetic_to_ecef(lat-h, lon)
        east = geodetic_to_ecef(lat, lon+h)-geodetic_to_ecef(lat, lon-h)
        assert_allclose(north/np.linalg.norm(north), r[:, 0], atol=1e-10)
        assert_allclose(east/np.linalg.norm(east), r[:, 1], atol=1e-10)
        up = geodetic_to_ecef(lat, lon, 100)-geodetic_to_ecef(lat, lon, 0)
        assert_allclose(up/100, -r[:, 2], atol=1e-11)

    def test_nominal_and_error_layouts_and_copy_ownership(self):
        source = np.array([WGS84_A, 0, 0])
        state = NominalState(source, [1, 2, 3], [2, 0, 0, 0], [4, 5, 6], [7, 8, 9])
        source[0] = 0
        self.assertEqual(state.position_e[0], WGS84_A)
        self.assertEqual(state.as_vector().shape, (16,))
        assert_allclose(NominalState.from_vector(state.as_vector()).as_vector(), state.as_vector())
        error = NavigationError.from_vector(np.arange(15))
        assert_allclose(error.attitude_b, [6, 7, 8])
        assert_allclose(error.as_vector(), np.arange(15))
        with self.assertRaises(ValueError):
            state.position_e[0] = 0
        with self.assertRaises(ValueError):
            NominalState.from_vector(np.zeros(15))
        with self.assertRaises(ValueError):
            NavigationError.from_vector(np.zeros(16))

    def test_invalid_coordinates_and_arrays(self):
        for lat in (np.nan, np.inf, np.pi):
            with self.assertRaises(ValueError):
                geodetic_to_ecef(lat, 0)
        for bad in ([np.nan, 0, 0], [1, 2], [[1, 2, 3]]):
            with self.assertRaises(ValueError):
                ImuSample(bad, [0, 0, 0])
        with self.assertRaises(ValueError):
            EarthModel(mu=-1)


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.r = geodetic_to_ecef(np.deg2rad(45), np.deg2rad(-93), 250)
        self.q = exp([0.4, -0.2, 0.6])
        self.free = EarthModel(mu=0, rotation_rate=0)

    def test_stationary_ecef_with_earth_rotation_and_nonzero_bias(self):
        earth = EarthModel()
        ba, bg = np.array([0.03, -0.04, 0.02]), np.array([1e-4, -2e-4, 3e-4])
        state = NominalState(self.r, np.zeros(3), self.q, ba, bg)
        rot = rotation_matrix(self.q)
        imu = ImuSample(-rot.T @ earth.effective_gravity(self.r)+ba,
                        rot.T @ earth.omega_e+bg)
        original = state.as_vector()
        # Irregular durations: support force cancels gravity at an arbitrary pose.
        for dt in [0.007, 0.023, 0.041, 0.019]*30:
            state = predict(state, imu, dt)
        assert_allclose(state.position_e, self.r, atol=1e-8, rtol=0)
        assert_allclose(state.velocity_e, 0, atol=2e-13)
        assert_allclose(rotation_matrix(state.quaternion_eb), rot, atol=2e-15)
        assert_allclose(state.as_vector()[10:], original[10:], atol=0)

    def test_constant_velocity_analytical_free_environment(self):
        velocity = np.array([13.0, -4.0, 2.0])
        state = NominalState(self.r, velocity, self.q)
        start = state.as_vector()
        intervals = [0.013, 0.031, 0.1, 0.007]*20
        for dt in intervals:
            state = predict(state, ImuSample([0, 0, 0], [0, 0, 0]), dt, earth=self.free)
        assert_allclose(state.position_e, self.r+sum(intervals)*velocity, atol=5e-7, rtol=0)
        assert_allclose(state.velocity_e, velocity, atol=0)
        assert_allclose(start[6:10], self.q)

    def test_constant_velocity_on_rotating_gravitating_earth(self):
        earth = EarthModel()
        velocity = np.array([12.0, -3.0, 0.5])
        state = NominalState(self.r, velocity, self.q)
        rot = rotation_matrix(self.q)
        elapsed = 0.0
        for dt in [0.01, 0.03, 0.017, 0.043]*10:
            # Inverse dynamics at true interval midpoint, not estimated position.
            midpoint = self.r + velocity*(elapsed+dt/2)
            force = rot.T @ (-earth.effective_gravity(midpoint)+2*np.cross(earth.omega_e, velocity))
            state = predict(state, ImuSample(force, rot.T @ earth.omega_e), dt, earth=earth)
            elapsed += dt
        assert_allclose(state.position_e, self.r+elapsed*velocity, atol=2e-7, rtol=0)
        assert_allclose(state.velocity_e, velocity, atol=2e-9, rtol=0)

    def test_known_ecef_acceleration_and_bias_compensation(self):
        acceleration, velocity = np.array([0.3, -0.2, 1.0]), np.array([2.0, -1.0, 0.5])
        ba, bg = np.array([0.02, 0.03, -0.01]), np.array([0.1, -0.03, 0.02])
        state = NominalState(self.r, velocity, self.q, ba, bg)
        imu = ImuSample(rotation_matrix(self.q).T @ acceleration+ba, bg)
        intervals = [0.01, 0.017, 0.033, 0.04]*10
        for dt in intervals:
            state = predict(state, imu, dt, earth=self.free)
        t = sum(intervals)
        assert_allclose(state.velocity_e, velocity+t*acceleration, atol=2e-14, rtol=0)
        assert_allclose(state.position_e, self.r+t*velocity+0.5*t*t*acceleration, atol=1e-7, rtol=0)

    def test_known_angular_rotation_with_earth_left_rotation(self):
        earth = EarthModel()
        rate = np.array([0.3, -0.4, 0.7])
        state = NominalState(self.r, [0, 0, 0], self.q)
        intervals = [0.013, 0.027, 0.04]*20
        for dt in intervals:
            state = predict(state, ImuSample([0, 0, 0], rate), dt, earth=earth)
        t = sum(intervals)
        # Exact attitude solution for constant body inertial rate and ECEF rate.
        truth = multiply(multiply(exp(-earth.omega_e*t), self.q), exp(rate*t))
        assert_allclose(rotation_matrix(state.quaternion_eb), rotation_matrix(truth), atol=4e-12, rtol=0)
        self.assertLess(abs(np.linalg.norm(state.quaternion_eb)-1), 3e-16)

    def test_inertially_fixed_body_rotates_opposite_earth(self):
        state = NominalState(self.r, [0, 0, 0], self.q)
        earth = EarthModel()
        end = predict(state, ImuSample([0, 0, 0], [0, 0, 0]), 0.7, earth=earth)
        truth = multiply(exp(-earth.omega_e*0.7), self.q)
        assert_allclose(rotation_matrix(end.quaternion_eb), rotation_matrix(truth), atol=3e-15)

    def test_coriolis_sign_against_analytic_rotating_free_particle(self):
        # With no gravitation, an inertial free particle follows a straight line.
        # ECEF position is Rz(-Omega*t) @ (r0 + (v0+Omega×r0)*t).
        earth = EarthModel(mu=0, rotation_rate=0.02)
        v0 = np.array([100, -50, 2.0])
        state = NominalState(self.r, v0, self.q)
        t = 0.8
        end = predict(state, ImuSample([0, 0, 0], [0, 0, 0]), t, earth=earth)
        inertial_velocity = v0+np.cross(earth.omega_e, self.r)
        rot = rotation_matrix(exp(-earth.omega_e*t))
        truth_r = rot @ (self.r+inertial_velocity*t)
        truth_v = rot @ inertial_velocity-np.cross(earth.omega_e, truth_r)
        # Absolute ECEF additions accumulate tens of nanometers of rounding
        # (especially the constant z velocity); retain a sub-micrometer bound.
        assert_allclose(end.position_e, truth_r, atol=6e-8, rtol=0)
        assert_allclose(end.velocity_e, truth_v, atol=1e-10, rtol=0)

    def test_body_force_rotates_through_interval(self):
        # Independent closed-form integral of Rz(w*t) @ [f,0,0].
        # This catches using start/end attitude for every force RK stage.
        f, w, t = 2.0, 1.3, 0.8
        state = NominalState(self.r, [0, 0, 0], [1, 0, 0, 0])
        end = predict(state, ImuSample([f, 0, 0], [0, 0, w]), t, earth=self.free)
        velocity = [f/w*np.sin(w*t), f/w*(1-np.cos(w*t)), 0]
        displacement = [f/w**2*(1-np.cos(w*t)), f/w*(t-np.sin(w*t)/w), 0]
        assert_allclose(end.velocity_e, velocity, atol=2e-10, rtol=0)
        assert_allclose(end.position_e, self.r+displacement, atol=8e-9, rtol=0)
        # Verify truncation-error behavior independently of the acceptance bound.
        errors = []
        for h in (0.04, 0.02, 0.01):
            sample = predict(state, ImuSample([f, 0, 0], [0, 0, w]), t,
                             earth=self.free, max_step_s=h)
            errors.append(np.linalg.norm(sample.velocity_e-velocity))
        self.assertGreater(errors[0]/errors[1], 14)
        self.assertGreater(errors[1]/errors[2], 14)

    def test_gravity_magnitude_and_centrifugal_direction(self):
        earth = EarthModel()
        equator = np.array([WGS84_A, 0, 0])
        expected = -earth.mu/WGS84_A**2+earth.rotation_rate**2*WGS84_A
        assert_allclose(earth.effective_gravity(equator), [expected, 0, 0], atol=2e-15)
        with self.assertRaises(ValueError):
            earth.effective_gravity([0, 0, 0])

    def test_normalization_and_fourth_order_step_refinement(self):
        state = NominalState(self.r, [0, 0, 0], self.q*5)
        rate = np.array([1.0, -0.3, 2.0])
        truth = rotation_matrix(multiply(self.q, exp(rate*0.8)))
        errors = []
        for h in (0.2, 0.1, 0.05):
            end = predict(state, ImuSample([0, 0, 0], rate), 0.8,
                          earth=self.free, max_step_s=h)
            self.assertLess(abs(np.linalg.norm(end.quaternion_eb)-1), 3e-16)
            errors.append(np.linalg.norm(rotation_matrix(end.quaternion_eb)-truth))
        self.assertGreater(errors[0]/errors[1], 14)
        self.assertGreater(errors[1]/errors[2], 14)

    def test_invalid_dt_and_gap_policy(self):
        state = NominalState(self.r, [0, 0, 0], self.q)
        imu = ImuSample([0, 0, 0], [0, 0, 0])
        for dt in (0, -0.01, np.nan, np.inf, 1.01):
            with self.assertRaises(ValueError):
                predict(state, imu, dt)
        with self.assertRaises(ValueError):
            predict(state, imu, 0.01, max_step_s=0)

    def test_prediction_does_not_mutate_inputs(self):
        state = NominalState(self.r, [1, 2, 3], self.q)
        imu = ImuSample([1, 0, 2], [0.1, 0.2, -0.1])
        before = state.as_vector()
        force = imu.specific_force_b.copy()
        predict(state, imu, 0.02)
        assert_allclose(state.as_vector(), before, atol=0)
        assert_allclose(imu.specific_force_b, force, atol=0)


if __name__ == "__main__":
    unittest.main()
