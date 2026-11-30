"""Independent local-error Jacobian, analytical covariance and nonlinear MC tests."""

from pathlib import Path
import sys
import unittest
import warnings

import numpy as np
from numpy.testing import assert_allclose
from scipy.linalg import expm
from scipy.stats import chi2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from honeywell_nav import EarthModel, ImuSample, NominalState, predict
from honeywell_nav.covariance import (checked_covariance, discretize,
                                     predict_with_covariance, propagate_covariance)
from honeywell_nav.error_dynamics import continuous_matrices, gravity_gradient, skew
from honeywell_nav.frames import geodetic_to_ecef
from honeywell_nav.process_noise import (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT,
                                        GYRO_BIAS_UNIT, NoiseDensity, ProcessNoise)
from honeywell_nav.quaternion import exp, multiply, rotation_matrix


def noise(a=0.0, g=0.0, ba=0.0, bg=0.0):
    # Deliberately synthetic, not inferred hardware specifications.
    return ProcessNoise(NoiseDensity(a, ACCEL_UNIT), NoiseDensity(g, GYRO_UNIT),
                        NoiseDensity(ba, ACCEL_BIAS_UNIT), NoiseDensity(bg, GYRO_BIAS_UNIT))


def perturbed(state, dx):
    return NominalState(state.position_e+dx[:3], state.velocity_e+dx[3:6],
                        multiply(state.quaternion_eb, exp(dx[6:9])),
                        state.accel_bias_b+dx[9:12], state.gyro_bias_b+dx[12:15])


def local_error(reference, other):
    q = multiply(reference.quaternion_eb*[1, -1, -1, -1], other.quaternion_eb)
    if q[0] < 0:
        q = -q
    n = np.linalg.norm(q[1:])
    theta = 2*q[1:] if n < 1e-12 else 2*np.arctan2(n, q[0])*q[1:]/n
    return np.r_[other.position_e-reference.position_e,
                 other.velocity_e-reference.velocity_e, theta,
                 other.accel_bias_b-reference.accel_bias_b,
                 other.gyro_bias_b-reference.gyro_bias_b]


def exact_error_rate(state, imu, dx, driving_noise, earth):
    """Nonlinear error ODE, derived via R_nom.T R_true, not using F/G.

    Theta derivative uses the SO(3) right-Jacobian inverse. This provides
    stable instantaneous finite differences without subtracting ECEF positions
    after extremely short propagation intervals.
    """
    true = perturbed(state, dx)
    rn, rt = rotation_matrix(state.quaternion_eb), rotation_matrix(true.quaternion_eb)
    fn = imu.specific_force_b-state.accel_bias_b
    ft = imu.specific_force_b-true.accel_bias_b-driving_noise[:3]
    wnom = imu.angular_rate_ib_b-state.gyro_bias_b
    wtrue = imu.angular_rate_ib_b-true.gyro_bias_b-driving_noise[3:6]
    e = rn.T @ rt
    # E_dot = -[wnom]x E + E[wtrue]x, hence body tangent = wtrue-E.T wnom.
    theta = dx[6:9]
    angle = np.linalg.norm(theta)
    k = skew(theta)
    if angle < 1e-4:
        jr_inv = np.eye(3)+0.5*k+(1/12+angle**2/720)*k@k
    else:
        jr_inv = np.eye(3)+0.5*k+(1/angle**2-(1+np.cos(angle))/(2*angle*np.sin(angle)))*k@k
    # Difference the gravity terms first: amplified Earth rotation makes each
    # hundreds of m/s², and adding a tiny noise perturbation before subtracting
    # that common value needlessly destroys finite-difference precision.
    dv = (rt @ ft-rn @ fn + (earth.effective_gravity(true.position_e)
          - earth.effective_gravity(state.position_e))-2*np.cross(earth.omega_e, dx[3:6]))
    return np.r_[dx[3:6], dv, jr_inv @ (wtrue-e.T @ wnom), driving_noise[6:]]


class JacobianTests(unittest.TestCase):
    def setUp(self):
        self.earth = EarthModel(rotation_rate=0.013)  # amplifies missed Earth terms
        self.state = NominalState(geodetic_to_ecef(0.8, -1.6, 230), [11, -4, 2],
                                  exp([0.4, -0.2, 0.7]), [0.03, -0.02, 0.01],
                                  [0.001, -0.002, 0.003])
        self.imu = ImuSample([1, -2, 8], [0.2, -0.3, 0.7])

    def test_full_F_central_differences_nonlinear_error_dynamics(self):
        f, _ = continuous_matrices(self.state, self.imu, earth=self.earth)
        for factor in (1.0, 0.3, 0.1):
            steps = np.r_[np.full(3, 2.0), np.full(3, 1e-3), np.full(9, 2e-4)]*factor
            numerical = np.empty((15, 15))
            for i, h in enumerate(steps):
                d = np.eye(15)[i]*h
                numerical[:, i] = (exact_error_rate(self.state, self.imu, d, np.zeros(12), self.earth)
                                   - exact_error_rate(self.state, self.imu, -d, np.zeros(12), self.earth))/(2*h)
            assert_allclose(numerical, f, atol=8e-8, rtol=3e-7)

    def test_full_G_central_differences_nonlinear_noise(self):
        _, g = continuous_matrices(self.state, self.imu, earth=self.earth)
        for h in (1e-3, 1e-4, 1e-5):
            numerical = np.column_stack([
                (exact_error_rate(self.state, self.imu, np.zeros(15), np.eye(12)[i]*h, self.earth)
                 - exact_error_rate(self.state, self.imu, np.zeros(15), -np.eye(12)[i]*h, self.earth))/(2*h)
                for i in range(12)])
            assert_allclose(numerical, g, atol=2e-9, rtol=1e-9)

    def test_gravity_gradient_finite_difference(self):
        expected = gravity_gradient(self.state.position_e, self.earth)
        for h in (10.0, 1.0, 0.1):
            numerical = np.column_stack([
                (self.earth.effective_gravity(self.state.position_e+np.eye(3)[i]*h)
                 - self.earth.effective_gravity(self.state.position_e-np.eye(3)[i]*h))/(2*h)
                for i in range(3)])
            assert_allclose(numerical, expected, atol=2e-12, rtol=2e-7)

    def test_local_attitude_earth_cancellation_and_expected_blocks(self):
        f, g = continuous_matrices(self.state, self.imu, earth=self.earth)
        f_no_earth, _ = continuous_matrices(self.state, self.imu, earth=EarthModel(rotation_rate=0))
        assert_allclose(f[6:9], f_no_earth[6:9], atol=0)
        assert_allclose(f[6:9, 6:9], -skew(self.imu.angular_rate_ib_b-self.state.gyro_bias_b), atol=0)
        assert_allclose(f[3:6, 3:6], -2*skew(self.earth.omega_e), atol=0)
        assert_allclose(f[9:, :], 0, atol=0)
        assert_allclose(g[9:, 6:], np.eye(6), atol=0)

    def test_discrete_nominal_perturbations_match_transition(self):
        dt = 0.04
        result = predict_with_covariance(self.state, np.zeros((15, 15)), self.imu,
                                         dt, noise(), earth=self.earth, max_step_s=0.002)
        nominal_end = predict(self.state, self.imu, dt, earth=self.earth, max_step_s=0.002)
        # Finite differences of the actual Stage 1 RK4 trajectory for all columns.
        steps = np.r_[np.full(3, 2.0), np.full(3, 0.02), np.full(9, 2e-4)]
        numerical = []
        for i, h in enumerate(steps):
            d = np.eye(15)[i]*h
            plus = predict(perturbed(self.state, d), self.imu, dt, earth=self.earth, max_step_s=0.002)
            minus = predict(perturbed(self.state, -d), self.imu, dt, earth=self.earth, max_step_s=0.002)
            numerical.append((local_error(nominal_end, plus)-local_error(nominal_end, minus))/(2*h))
        assert_allclose(np.column_stack(numerical), result.phi, atol=4e-5, rtol=2e-4)


class DiscretizationTests(unittest.TestCase):
    def test_zero_F_and_small_dt(self):
        rng = np.random.default_rng(17)
        g = rng.normal(size=(15, 12))
        qc = noise(0.2, 0.003, 0.01, 0.0001).continuous_covariance()
        phi, qd = discretize(np.zeros((15, 15)), g, qc, 0.13)
        assert_allclose(phi, np.eye(15), atol=0)
        assert_allclose(qd, 0.13*g @ qc @ g.T, atol=1e-16, rtol=1e-13)
        f = np.diag(np.arange(15)*0.01)
        phi, qd = discretize(f, g, qc, 1e-7)
        assert_allclose(phi, np.eye(15)+f*1e-7, atol=1e-15)
        assert_allclose(qd/1e-7, g@qc@g.T, atol=5e-9, rtol=3e-8)

    def test_acceleration_noise_analytical_integrated_wiener(self):
        f = np.array([[0.0, 1.0], [0.0, 0.0]])
        g = np.array([[0.0], [1.0]])
        t, sigma = 0.7, 0.3
        phi, qd = discretize(f, g, [[sigma*sigma]], t)
        assert_allclose(phi, [[1, t], [0, 1]], atol=1e-16)
        assert_allclose(qd, sigma**2*np.array([[t**3/3, t**2/2], [t**2/2, t]]), atol=1e-17)

    def test_van_loan_against_independent_gauss_legendre_integral(self):
        rng = np.random.default_rng(142)
        f = rng.normal(size=(5, 5))*0.3
        g = rng.normal(size=(5, 3))
        qc = np.diag([0.1, 0.03, 0.2])
        t = 0.8
        phi, qd = discretize(f, g, qc, t)
        nodes, weights = np.polynomial.legendre.leggauss(32)
        independent = np.zeros((5, 5))
        for node, weight in zip(nodes, weights):
            # Independent Taylor exponential (no Van Loan and no scipy expm).
            a = f*((node+1)*t/2)
            term, e = np.eye(5), np.eye(5)
            for k in range(1, 40):
                term = term @ a/k
                e += term
            independent += weight*t/2*(e@g@qc@g.T@e.T)
        assert_allclose(qd, independent, atol=2e-16, rtol=2e-14)
        assert_allclose(phi, expm(f*t), atol=3e-16)

    def test_constant_coefficients_semigroup_variable_intervals(self):
        rng = np.random.default_rng(331)
        f, g = rng.normal(size=(15, 15))*0.1, rng.normal(size=(15, 12))*0.2
        qc = noise(0.1, 0.02, 0.03, 0.004).continuous_covariance()
        whole_phi, whole_q = discretize(f, g, qc, 0.6)
        total_phi, total_q = np.eye(15), np.zeros((15, 15))
        for dt in (0.07, 0.11, 0.13, 0.29):
            phi, q = discretize(f, g, qc, dt)
            total_q = propagate_covariance(total_q, phi, q)
            total_phi = phi @ total_phi
        assert_allclose(total_phi, whole_phi, atol=1e-15)
        assert_allclose(total_q, whole_q, atol=3e-17, rtol=3e-14)

    def test_bias_growth_and_coupled_polynomial_terms(self):
        state = NominalState([6378137, 0, 0], [0, 0, 0], [1, 0, 0, 0])
        earth = EarthModel(mu=0, rotation_rate=0)
        f, g = continuous_matrices(state, ImuSample([0, 0, 0], [0, 0, 0]), earth=earth)
        t, sa, sg = 0.8, 0.2, 0.01
        phi, qd = discretize(f, g, noise(ba=sa, bg=sg).continuous_covariance(), t)
        # x_dot=v, v_dot=-ba, ba_dot=sa*dW. Independent polynomial integrals.
        for i in range(3):
            self.assertAlmostEqual(qd[9+i, 9+i], sa**2*t, places=15)
            self.assertAlmostEqual(qd[3+i, 3+i], sa**2*t**3/3, places=15)
            self.assertAlmostEqual(qd[i, i], sa**2*t**5/20, places=15)
            self.assertAlmostEqual(qd[i, 9+i], -sa**2*t**3/6, places=15)
            self.assertAlmostEqual(qd[3+i, 9+i], -sa**2*t*t/2, places=15)
            self.assertAlmostEqual(qd[12+i, 12+i], sg**2*t, places=15)
            self.assertAlmostEqual(qd[6+i, 6+i], sg**2*t**3/3, places=15)
            self.assertAlmostEqual(qd[6+i, 12+i], -sg**2*t*t/2, places=15)

    def test_zero_noise_deterministic_covariance(self):
        rng = np.random.default_rng(8)
        f = rng.normal(size=(15, 15))*0.2
        a = rng.normal(size=(15, 15))
        p = a @ a.T
        phi, qd = discretize(f, np.eye(15), np.zeros((15, 15)), 0.2)
        assert_allclose(qd, 0, atol=0)
        assert_allclose(propagate_covariance(p, phi, qd), phi@p@phi.T, atol=1e-14)
        assert_allclose(propagate_covariance(np.zeros((15, 15)), phi, qd), 0, atol=0)


class ValidationAndPredictionTests(unittest.TestCase):
    def setUp(self):
        self.state = NominalState(geodetic_to_ecef(0.7, -1.6, 220), [10, -5, 2],
                                  exp([0.2, 0.5, -0.1]))
        self.imu = ImuSample([1, -2, 8], [0.3, -0.2, 0.5])

    def test_noise_units_and_covariance(self):
        n = noise([0.1, 0.2, 0.3], 0.01, 0.02, 0.001)
        assert_allclose(np.diag(n.continuous_covariance())[:3], [0.01, 0.04, 0.09])
        for unit in ("deg/s/sqrt(Hz)", "g/sqrt(Hz)", "m/s^2", "rad/s", "", "m/s^2/sqrt(h)"):
            with self.assertRaises(ValueError):
                NoiseDensity(0.1, unit)
        with self.assertRaises(ValueError):
            ProcessNoise(NoiseDensity(0.1, GYRO_UNIT), *[NoiseDensity(0, u) for u in
                         (GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT)])
        with self.assertRaises(TypeError):
            ProcessNoise(0.1, 0.1, 0.1, 0.1)

    def test_invalid_noise_parameters(self):
        for value in (-0.1, np.nan, np.inf, [1, 2], [0, np.nan, 1], 1e200, 1e-200):
            with self.assertRaises(ValueError):
                NoiseDensity(value, ACCEL_UNIT)

    def test_substantial_covariance_defects_raise_and_tiny_negative_warns(self):
        for p in (np.eye(14), np.full((15, 15), np.nan), np.diag([-1]+[1]*14)):
            with self.assertRaises(ValueError):
                checked_covariance(p)
        p = np.eye(15)
        p[0, 1] = 0.01
        with self.assertRaises(ValueError):
            checked_covariance(p)
        # A high variance in meters must not hide a bad gyro-bias variance.
        p = np.diag([1e20]+[1]*13+[-1e-20])
        with self.assertRaises(ValueError):
            checked_covariance(p)
        tiny = np.array([[1.0, 1+1e-12], [1+1e-12, 1]])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            returned = checked_covariance(tiny, 2)
        self.assertTrue(caught)
        self.assertLess(np.linalg.eigvalsh(returned)[0], 0)  # not clipped

    def test_propagation_symmetry_psd_and_input_ownership(self):
        p = np.diag(np.linspace(0.001, 0.03, 15))
        original = p.copy()
        result = predict_with_covariance(self.state, p, self.imu, 0.17, noise(0.1, 0.002, 0.01, 0.0002))
        assert_allclose(result.covariance, result.covariance.T, atol=0)
        self.assertGreaterEqual(np.linalg.eigvalsh(result.covariance)[0], 0)
        assert_allclose(result.covariance, result.phi@p@result.phi.T+result.qd, atol=1e-17)
        assert_allclose(p, original, atol=0)
        nominal = predict(self.state, self.imu, 0.17)
        assert_allclose(result.state.as_vector(), nominal.as_vector(), atol=0)

    def test_variable_timestep_and_substep_replay(self):
        n, p = noise(0.1, 0.002, 0.01, 0.0002), np.eye(15)*0.01
        whole = predict_with_covariance(self.state, p, self.imu, 0.12, n, max_step_s=0.01)
        same_state, same_covariance = self.state, p
        for _ in range(12):
            replay = predict_with_covariance(same_state, same_covariance, self.imu, 0.01, n)
            same_state, same_covariance = replay.state, replay.covariance
        assert_allclose(same_state.as_vector(), whole.state.as_vector(), atol=0)
        assert_allclose(same_covariance, whole.covariance, atol=3e-17, rtol=2e-14)
        state, covariance = self.state, p
        for dt in (0.03, 0.02, 0.07):
            part = predict_with_covariance(state, covariance, self.imu, dt, n, max_step_s=0.01)
            state, covariance = part.state, part.covariance
        assert_allclose(state.as_vector(), whole.state.as_vector(), atol=1e-8, rtol=0)
        # ceil(0.07/0.01) may be 8 due to floating-point arithmetic, exactly as
        # in Stage 1: different partitions have second-order covariance error.
        assert_allclose(covariance, whole.covariance, atol=1e-8, rtol=3e-7)

    def test_zero_noise_nominal_and_covariance(self):
        result = predict_with_covariance(self.state, np.zeros((15, 15)), self.imu, 0.06, noise())
        assert_allclose(result.covariance, 0, atol=0)
        assert_allclose(result.qd, 0, atol=0)
        assert_allclose(result.state.as_vector(), predict(self.state, self.imu, 0.06).as_vector(), atol=0)

    def test_midpoint_time_varying_covariance_refinement(self):
        n, p = noise(0.2, 0.01, 0.03, 0.002), np.eye(15)*0.01
        fast_imu = ImuSample([3, -2, 7], [1.2, -0.5, 2])
        reference = predict_with_covariance(self.state, p, fast_imu, 0.4, n, max_step_s=0.001)
        errors = []
        for h in (0.08, 0.04, 0.02):
            result = predict_with_covariance(self.state, p, fast_imu, 0.4, n, max_step_s=h)
            errors.append(np.linalg.norm(result.covariance-reference.covariance))
        self.assertGreater(errors[0]/errors[1], 3.5)
        self.assertGreater(errors[1]/errors[2], 3.5)

    def test_invalid_timesteps_and_discretization_inputs(self):
        for dt in (0, -0.1, np.nan, np.inf):
            with self.assertRaises(ValueError):
                discretize(np.eye(15), np.eye(15), np.eye(15), dt)
            with self.assertRaises(ValueError):
                predict_with_covariance(self.state, np.eye(15), self.imu, dt, noise())
        for kwargs in ({"max_step_s": 0}, {"max_interval_s": np.inf}, {"max_interval_s": 0.01}):
            with self.assertRaises(ValueError):
                predict_with_covariance(self.state, np.eye(15), self.imu, 0.02, noise(), **kwargs)
        for f, g, q in ((np.zeros((2, 3)), np.eye(2), np.eye(2)),
                        (np.eye(2), np.zeros((3, 2)), np.eye(2)),
                        (np.eye(2)*np.nan, np.eye(2), np.eye(2)),
                        (np.eye(2), np.eye(2), -np.eye(2))):
            with self.assertRaises(ValueError):
                discretize(f, g, q, 0.1)


def batch_exp(v):
    """Independent Rodrigues implementation for vectorized Monte Carlo truth."""
    angle = np.linalg.norm(v, axis=1)
    k = np.zeros((len(v), 3, 3))
    k[:, 0, 1], k[:, 0, 2] = -v[:, 2], v[:, 1]
    k[:, 1, 0], k[:, 1, 2] = v[:, 2], -v[:, 0]
    k[:, 2, 0], k[:, 2, 1] = -v[:, 1], v[:, 0]
    return (np.eye(3)+np.sinc(angle/np.pi)[:, None, None]*k
            + (0.5*np.sinc(angle/(2*np.pi))**2)[:, None, None]*(k@k))


def monte_carlo_errors(sample_count, step, seed):
    """Nonlinear noisy truth, independently integrated, NOT sampling Qd.

    Integrates rotation matrices via Rodrigues, analytic central gravity and
    independent Gaussian sensor/bias increments; no production F/G/Phi/Qd.
    Truth is compared to a separate noiseless integration of the SAME scheme.
    """
    rng = np.random.default_rng(seed)
    earth = EarthModel()
    omega = earth.omega_e
    r0 = geodetic_to_ecef(0.8, -1.6, 230)
    rot0 = rotation_matrix(exp([0.3, -0.4, 0.2]))
    force, gyro = np.array([1.0, -0.5, 9.0]), np.array([0.2, -0.1, 0.3])
    # One additional deterministic trajectory uses zero stochastic increments.
    n = sample_count+1
    r, v = np.tile(r0, (n, 1)), np.tile([10.0, -2.0, 1.0], (n, 1))
    rot = np.tile(rot0, (n, 1, 1))
    ba, bg = np.zeros((n, 3)), np.zeros((n, 3))
    amplitudes = np.array([0.03]*3+[0.001]*3+[0.004]*3+[0.0002]*3)
    earth_half = batch_exp((-omega*step/2)[None, :])[0]
    for _ in range(round(0.3/step)):
        dw = np.zeros((n, 12))
        dw[:-1] = rng.normal(size=(sample_count, 12))*np.sqrt(step)*amplitudes
        midpoint_ba, midpoint_bg = ba+0.5*dw[:, 6:9], bg+0.5*dw[:, 9:12]
        angle = (gyro-midpoint_bg)*step-dw[:, 3:6]
        rot_mid = earth_half @ rot @ batch_exp(angle/2)
        r_mid = r+v*step/2
        radii = np.linalg.norm(r_mid, axis=1)
        gravity = -earth.mu*r_mid/radii[:, None]**3-np.cross(omega, np.cross(omega, r_mid))
        a = np.einsum('nij,nj->ni', rot_mid, force-midpoint_ba)+gravity-2*np.cross(omega, v)
        dv_noise = -np.einsum('nij,nj->ni', rot_mid, dw[:, :3])
        r += v*step+0.5*a*step**2+0.5*dv_noise*step
        v += a*step+dv_noise
        rot = earth_half @ (earth_half @ rot) @ batch_exp(angle)
        ba += dw[:, 6:9]
        bg += dw[:, 9:12]
    relative = rot[-1].T @ rot[:-1]
    # Small-error log (arcsin branch; stochastic angles are far below pi/2).
    vee = 0.5*np.column_stack((relative[:, 2, 1]-relative[:, 1, 2],
                               relative[:, 0, 2]-relative[:, 2, 0],
                               relative[:, 1, 0]-relative[:, 0, 1]))
    sine = np.linalg.norm(vee, axis=1)
    factor = np.ones(sample_count)
    nonzero = sine > 1e-12
    factor[nonzero] = np.arcsin(sine[nonzero])/sine[nonzero]
    return np.column_stack((r[:-1]-r[-1], v[:-1]-v[-1], vee*factor[:, None], ba[:-1], bg[:-1]))


class MonteCarloTests(unittest.TestCase):
    def test_independent_nonlinear_noise_covariance_and_nees(self):
        state = NominalState(geodetic_to_ecef(0.8, -1.6, 230), [10, -2, 1], exp([0.3, -0.4, 0.2]))
        imu = ImuSample([1, -0.5, 9], [0.2, -0.1, 0.3])
        result = predict_with_covariance(state, np.zeros((15, 15)), imu, 0.3,
                                         noise(0.03, 0.001, 0.004, 0.0002), max_step_s=0.002)
        n, dof = 6000, 15
        # 99.9% chi-square ensemble bounds. Two independent seeds and truth
        # timesteps check finite-integration/noise discretization sensitivity.
        for seed, step in ((2101, 0.002), (2102, 0.001)):
            errors = monte_carlo_errors(n, step, seed)
            chol = np.linalg.cholesky(result.covariance)
            whitened = np.linalg.solve(chol, errors.T).T
            empirical = np.cov(whitened, rowvar=False)
            mean_nees = np.mean(np.sum(whitened**2, axis=1))
            lower, upper = chi2.ppf([0.0005, 0.9995], n*dof)/n
            self.assertTrue(lower < mean_nees < upper, (seed, mean_nees, lower, upper))
            # Correlated modes can pass aggregate NEES; also check all whitened
            # variances, correlations and mean. Conservative familywise bounds.
            assert_allclose(np.diag(empirical), 1, atol=0.09, rtol=0)
            off_diagonal = empirical-np.diag(np.diag(empirical))
            self.assertLess(np.max(np.abs(off_diagonal)), 0.065)
            self.assertLess(np.max(np.abs(whitened.mean(axis=0))), 0.06)
            threshold = chi2.ppf(0.95, dof)
            coverage = np.mean(np.sum(whitened**2, axis=1) <= threshold)
            self.assertTrue(0.935 < coverage < 0.965, coverage)
            print(f"\nMC seed={seed}, dt={step:g}, N={n}: mean NEES={mean_nees:.6f}, "
                  f"99.9% bounds=[{lower:.6f},{upper:.6f}], 95% coverage={coverage:.4f}, "
                  f"max variance defect={np.max(np.abs(np.diag(empirical)-1)):.5f}, "
                  f"max whitened offdiag={np.max(np.abs(off_diagonal)):.5f}")


if __name__ == "__main__":
    unittest.main()
