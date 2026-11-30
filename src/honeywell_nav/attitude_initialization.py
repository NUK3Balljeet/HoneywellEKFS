"""Static raw-vector acquisition on SO(3), separate from the local ES-EKF.

No hardware defaults. The prior attitude is deliberately uninformative and
must be independent of the retained joint prior. All other correlations survive.
Inputs are disjoint from both the prior's observations and subsequent updates.
"""
from dataclasses import dataclass
import numpy as np
from scipy.linalg import block_diag, solve_triangular
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from scipy.stats import chi2

from .covariance import checked_covariance
from .earth import EarthModel
from .error_dynamics import skew, gravity_gradient
from .measurement_update import right_jacobian
from .quaternion import rotation_matrix
from .state import OscillatorState
from .sensor_measurements.common import evidence, finite


@dataclass(frozen=True)
class StaticWindow:
    """Body-axis raw IMU; full 6N covariance includes temporal correlations.

    Constant biases are states, NEVER included as independent sample noise.
    Magnetics are supplied separately as one vector Measurement, in body axes.
    rest_evidence is independent of the IMU (fixture/contact/validated motion
    monitor). Empty evidence permits diagnostics but forbids handoff.
    """
    times_s: object
    accelerometer_mps2: object
    gyroscope_radps: object
    covariance: object
    acquisition_ids: tuple
    provenance: str
    rest_evidence: str = ""

    def __post_init__(self):
        evidence(self.provenance, 'IMU window provenance')
        t = np.array(self.times_s, float, copy=True)
        a = np.array(self.accelerometer_mps2, float, copy=True)
        g = np.array(self.gyroscope_radps, float, copy=True)
        ids = tuple(self.acquisition_ids)
        if (t.ndim != 1 or len(t) < 3 or not np.all(np.isfinite(t)) or
                np.any(np.diff(t) <= 0) or a.shape != (len(t), 3) or g.shape != a.shape or
                not np.all(np.isfinite(a)) or not np.all(np.isfinite(g))):
            raise ValueError('finite increasing window and Nx3 SI raw IMU required')
        if len(ids) != len(t) or len(set(ids)) != len(ids):
            raise ValueError('one distinct IMU conversion ID per sample required')
        for key in ids:
            evidence(key, 'IMU acquisition ID')
        if not isinstance(self.rest_evidence, str):
            raise TypeError('rest_evidence must be text')
        c = checked_covariance(self.covariance, 6*len(t), name='joint IMU noise')
        np.linalg.cholesky(c)
        for name, value in [('times_s', t), ('accelerometer_mps2', a),
                            ('gyroscope_radps', g), ('covariance', c)]:
            value.setflags(write=False)
            object.__setattr__(self, name, value)
        object.__setattr__(self, 'acquisition_ids', ids)

    def statistics(self):
        """GLS constant-vector mean, uncertainty and nonstationarity chi-square."""
        n = len(self.times_s)
        y = np.column_stack((self.accelerometer_mps2, self.gyroscope_radps)).ravel()
        design = np.tile(np.eye(6), (n, 1))
        chol = np.linalg.cholesky(self.covariance)
        h = solve_triangular(chol, design, lower=True)
        z = solve_triangular(chol, y, lower=True)
        cov = np.linalg.inv(h.T@h)
        mean = cov@h.T@z
        return mean, cov, float(np.sum((z-h@mean)**2)), 6*n-6


@dataclass(frozen=True)
class InitializationPolicy:
    minimum_duration_s: float
    maximum_force_norm_error_mps2: float
    maximum_rate_radps: float
    minimum_field_sine: float
    maximum_attitude_sigma_rad: float
    confidence: float = .99

    def __post_init__(self):
        for name in ('minimum_duration_s', 'maximum_force_norm_error_mps2',
                     'maximum_rate_radps', 'minimum_field_sine', 'maximum_attitude_sigma_rad'):
            object.__setattr__(self, name, finite(getattr(self, name), name, positive=True))
        if not 0 < self.confidence < 1 or self.minimum_field_sine >= 1:
            raise ValueError('invalid geometry/confidence policy')


def _triad(a, b):
    u = a/np.linalg.norm(a)
    v = np.cross(u, b); v /= np.linalg.norm(v)
    return np.column_stack((u, v, np.cross(u, v)))


class AttitudeInitializer:
    """Acquire attitude and biases with full joint MAP/Laplace covariance.

    Joint order [17-state navigation, pressure reference, baro bias, tx...].
    Prior attitude rows must have zero cross-covariance; its marginal is unused.
    Bias priors and non-attitude joint covariance must be positive definite.
    Reference/calibration systematic uncertainty must be independently calibrated
    negligible, or explicitly included in supplied vector covariance for this
    ONE acquisition (no repeated white-noise treatment downstream).
    """
    def __init__(self, policy, *, earth=None):
        self.policy = policy
        self.earth = EarthModel() if earth is None else earth

    def initialize(self, state, joint_covariance, window, magnetic_model,
                   magnetic_measurement, *, prior_observation_ids=frozenset(), multistart=True,
                   calibration_valid=True):
        if not isinstance(state, OscillatorState):
            raise TypeError('17-state oscillator navigation required')
        p = checked_covariance(joint_covariance, len(joint_covariance))
        n = len(p)
        if n < 17:
            raise ValueError('joint covariance must include all 17 navigation errors')
        keep = np.r_[0:6, 9:n]
        if np.any(p[np.ix_(range(6, 9), keep)] != 0):
            raise ValueError('uninformative attitude acquisition cannot discard prior attitude correlations')
        root = np.linalg.cholesky(p[np.ix_(keep, keep)])
        ids = frozenset(window.acquisition_ids)
        if magnetic_measurement is not None:
            if magnetic_measurement.observation_id in ids:
                raise ValueError('magnetic and IMU conversions must be distinct')
            ids |= {magnetic_measurement.observation_id}
        if ids & set(prior_observation_ids):
            raise ValueError('initialization observations already used in prior')
        mean, noise, static_nis, static_dof = window.statistics()
        result = dict(accepted=False, reason='', consumed_observation_ids=ids,
                      time_s=float(window.times_s[-1]), stationary_nis=static_nis,
                      stationary_dof=static_dof, hypotheses=[],
                      prior_state_vector=state.as_vector(), prior_joint_covariance=p.copy(),
                      window_start_s=float(window.times_s[0]))
        def refuse(reason):
            result['reason'] = reason
            return result
        if not isinstance(calibration_valid, bool):
            raise TypeError('calibration_valid must be an externally validated bool')
        if not calibration_valid:
            return refuse('invalid_magnetic_calibration')
        policy = self.policy
        if window.times_s[-1]-window.times_s[0] < policy.minimum_duration_s:
            return refuse('insufficient_static_duration')
        if static_nis > chi2.ppf(policy.confidence, static_dof):
            return refuse('nonstationary_variation')
        force_e = -self.earth.effective_gravity(state.position_e)
        force_b = mean[:3]-state.accel_bias_b
        if (abs(np.linalg.norm(force_b)-np.linalg.norm(force_e)) > policy.maximum_force_norm_error_mps2 or
                np.linalg.norm(mean[3:]-state.gyro_bias_b) > policy.maximum_rate_radps):
            return refuse('nonstationary_mean')
        if not window.rest_evidence.strip():
            return refuse('rest_not_independently_confirmed')
        up_b = force_b/np.linalg.norm(force_b)
        tilt_jac = (np.eye(3)-np.outer(up_b, up_b))/np.linalg.norm(force_b)
        result.update(gravity_up_b=up_b,
            gravity_up_covariance=tilt_jac@(noise[:3,:3]+p[9:12,9:12])@tilt_jac.T,
            gravity_roll_pitch_rad=np.array([np.arctan2(-force_b[1],-force_b[2]),
                np.arctan2(force_b[0],np.linalg.norm(force_b[1:]))]),
            tilt_assumption='effective-gravity vertical; not exact geodetic NED Euler angles',
            heading_distribution='unresolved until independent second vector')
        m = magnetic_measurement
        if m is None or not m.valid:
            return refuse('heading_unresolved' if m is None else 'invalid_magnetic: '+m.invalid_reason)
        if m.units != ('T',)*3 or abs(m.timestamp_s-result['time_s']) > 1e-6:
            raise ValueError('body magnetic vector in Tesla required at window endpoint')
        field, _ = magnetic_model.reference.evaluate(state.position_e, result['time_s'])
        sine = np.linalg.norm(np.cross(force_e, field))/np.linalg.norm(force_e)/np.linalg.norm(field)
        measured_sine = np.linalg.norm(np.cross(force_b, m.value))/np.linalg.norm(force_b)/np.linalg.norm(m.value)
        if min(sine, measured_sine) < policy.minimum_field_sine:
            return refuse('ambiguous_field_geometry')
        base = _triad(force_e, field)@_triad(force_b, m.value).T
        # Scale additive variables using the FULL retained prior Cholesky.
        mapping = np.zeros((n, n)); mapping[np.ix_(keep, np.arange(3, n))] = root
        mapping[6:9, :3] = np.eye(3)
        z = np.r_[mean, m.value]
        chol = np.linalg.cholesky(block_diag(noise, m.covariance))

        def evaluate(x, origin=base):
            d = mapping@x
            rot = origin@Rotation.from_rotvec(x[:3]).as_matrix()
            position = state.position_e+d[:3]
            f = rot.T@(-self.earth.effective_gravity(position))
            w = rot.T@self.earth.omega_e
            b, gradient = magnetic_model.reference.evaluate(position, result['time_s'])
            b = rot.T@b
            prediction = np.r_[f+state.accel_bias_b+d[9:12],
                               w+state.gyro_bias_b+d[12:15], b]
            h = np.zeros((9, n))
            h[:3, :3] = -rot.T@gravity_gradient(position, self.earth)
            h[6:9, :3] = rot.T@gradient
            h[:3, 6:9], h[3:6, 6:9], h[6:9, 6:9] = skew(f), skew(w), skew(b)
            h[:3, 9:12] = np.eye(3); h[3:6, 12:15] = np.eye(3)
            transform = mapping.copy(); transform[6:9, :3] = right_jacobian(x[:3])
            residual = np.r_[solve_triangular(chol, prediction-z, lower=True), x[3:]]
            jac = np.vstack((solve_triangular(chol, h@transform, lower=True),
                             np.column_stack((np.zeros((n-3, 3)), np.eye(n-3)))))
            return residual, jac, rot, d, transform

        starts = [np.zeros(n)]
        if multistart:
            axis = force_b/np.linalg.norm(force_b)
            for angle in (-2*np.pi/3, 2*np.pi/3):
                start = np.zeros(n); start[:3] = axis*angle; starts.append(start)
        fits = []
        for start in starts:
            try:
                fit = least_squares(lambda x: evaluate(x)[0], start, jac=lambda x: evaluate(x)[1],
                                    max_nfev=100, ftol=1e-10, xtol=1e-10, gtol=1e-9)
            except (ValueError, np.linalg.LinAlgError) as exc:
                result['hypotheses'].append(dict(converged=False, reason=str(exc)))
                continue
            residual, jac, rot, d, transform = evaluate(fit.x)
            result['hypotheses'].append(dict(cost=float(fit.cost), converged=bool(fit.success),
                rotation_eb=rot.tolist()))
            if fit.success:
                fits.append((fit.cost, fit, rot, d, transform, jac))
        if not fits:
            return refuse('optimizer_failed')
        _, fit, rot, d, transform, jac = min(fits, key=lambda item: item[0])
        for cost, _, other, *_ in fits:
            if (2*(cost-fit.cost) < chi2.ppf(.95, 3) and
                    np.linalg.norm(Rotation.from_matrix(rot.T@other).as_rotvec()) > .2):
                return refuse('ambiguous_modes')
        # Re-evaluate at zero final attitude coordinates. Equivalent rotations
        # near 2pi must not create a singular exponential-coordinate Hessian.
        centered = fit.x.copy(); centered[:3] = 0
        _, jac, _, _, transform = evaluate(centered, origin=rot)
        _, values, vt = np.linalg.svd(jac, full_matrices=False)
        if values[-1] <= values[0]*1e-10:
            return refuse('unresolved_posterior_rank')
        cov = (transform@vt.T/values)@(transform@vt.T/values).T
        cov = checked_covariance(cov, n, name='acquired joint covariance')
        result.update(joint_covariance=cov, fit_statistic=float(2*fit.cost), fit_dof=6,
                      attitude_sigma_max_rad=float(np.sqrt(np.linalg.eigvalsh(cov[6:9, 6:9])[-1])),
                      joint_mean_correction=d)
        q = Rotation.from_matrix(rot).as_quat()
        result['state'] = OscillatorState(state.position_e+d[:3], state.velocity_e+d[3:6],
            np.r_[q[3], q[:3]], state.accel_bias_b+d[9:12], state.gyro_bias_b+d[12:15],
            state.frequency_offset+d[15], state.frequency_drift+d[16])
        if result['fit_statistic'] > chi2.ppf(policy.confidence, 6):
            return refuse('static_vector_model_rejected')
        if result['attitude_sigma_max_rad'] > policy.maximum_attitude_sigma_rad:
            return refuse('attitude_uncertainty_too_large')
        result.update(accepted=True, reason='accepted')
        return result


def calibrate_accelerometer(means_b, covariance, gravity_mps2, *, provenance):
    """Unknown static orientations: fit additive bias to a known-gravity sphere.

    No scale/misalignment calibration. Requires >=6 diverse poses, full rank and
    acceptable residual; single-pose bias is explicitly unidentifiable.
    Covariance of stacked pose means is supplied, including common errors.
    """
    evidence(provenance, 'multi-pose calibration provenance')
    gravity = finite(gravity_mps2, 'gravity', positive=True)
    a = np.asarray(means_b, float)
    if a.ndim != 2 or a.shape[1] != 3 or len(a) < 6 or not np.all(np.isfinite(a)):
        raise ValueError('at least six diverse finite static orientations required')
    c = checked_covariance(covariance, a.size)
    np.linalg.cholesky(c)
    bias = np.zeros(3)
    for _ in range(8):
        directions = a-bias; lengths = np.linalg.norm(directions, axis=1)
        if np.any(lengths == 0):
            raise ValueError('degenerate calibration')
        directions /= lengths[:, None]
        projection = np.zeros((len(a), a.size))
        for i, direction in enumerate(directions):
            projection[i, 3*i:3*i+3] = direction
        chol = np.linalg.cholesky(projection@c@projection.T)
        fit = least_squares(lambda b: solve_triangular(chol, np.linalg.norm(a-b, axis=1)-gravity, lower=True), bias)
        bias = fit.x
    directions = a-bias; directions /= np.linalg.norm(directions, axis=1)[:, None]
    h = solve_triangular(chol, -directions, lower=True)
    s = np.linalg.svd(h, compute_uv=False)
    if s[-1] < s[0]*.1:
        raise ValueError('accelerometer calibration orientations insufficiently diverse')
    statistic = float(2*fit.cost)
    return dict(accepted=bool(fit.success and statistic <= chi2.ppf(.99, len(a)-3)),
                bias_b_mps2=bias, covariance=np.linalg.inv(h.T@h),
                statistic=statistic, dof=len(a)-3, provenance=provenance)


def apply_to_handoff(handoff, result):
    """Same-epoch full-joint replacement after disjoint static acquisition.

    Use acquisition AFTER the coarse end epoch; the static window must not
    overlap prior propagation data. Caller must supply that independently
    validated joint prior at the window endpoint, without using window IMU.
    """
    if not result['accepted']:
        raise ValueError('refused/ambiguous attitude cannot enter EKF')
    if abs(handoff['time_s']-result['time_s']) > 1e-6:
        raise ValueError('handoff epochs differ; transport full joint covariance first')
    if np.shape(handoff['joint_covariance']) != result['joint_covariance'].shape:
        raise ValueError('joint nuisance ordering/dimensions differ')
    if (not np.array_equal(handoff['state'].as_vector(), result['prior_state_vector']) or
            not np.array_equal(handoff['joint_covariance'], result['prior_joint_covariance'])):
        raise ValueError('handoff must be the exact prior used in acquisition')
    if len(result['joint_mean_correction']) == 18:
        raise ValueError('handoff requires both pressure-reference and barometric-bias nuisances')
    output = dict(handoff)
    output.update(state=result['state'], joint_covariance=result['joint_covariance'].copy())
    d = result['joint_mean_correction']
    if len(d) > 17:
        output['reference_pressure_pa'] += d[17]
        output['barometric_bias_mean_m'] += d[18]
        output['transmitter_means'] = np.asarray(output['transmitter_means'])+d[19:]
    output['consumed_observation_ids'] = frozenset(handoff.get('consumed_observation_ids', ())) | result['consumed_observation_ids']
    return output
