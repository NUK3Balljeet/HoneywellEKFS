"""Independent seeded static acquisition MC; truth never enters initialization.

Run with --output NEW_DIRECTORY. No preexisting artifacts are overwritten.
Synthetic assumptions here are not hardware calibration parameters.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.linalg import block_diag
from scipy.stats import chi2, binomtest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from honeywell_nav.attitude_initialization import StaticWindow, InitializationPolicy, AttitudeInitializer
from honeywell_nav.state import OscillatorState
from honeywell_nav.sensor_measurements.common import Acquisition
from honeywell_nav.sensor_measurements.magnetic import MagneticCalibration, LocalMagneticReference, MagneticChecks, MagnetometerModel
from honeywell_nav.measurement_update import correct, Measurement, MeasurementPrediction
from honeywell_nav.error_dynamics import skew, gravity_gradient
from honeywell_nav.quaternion import rotation_matrix
from honeywell_nav.simulation.truth import ORIGIN, NED, FIELD_E
from honeywell_nav.simulation.consistency import nees

POLICY = InitializationPolicy(1.5, .3, .003, .1, np.deg2rad(8))


def fixture(seed=720000, scenario='small'):
    """Independent analytic stationary truth and per-sample discrete noise."""
    rng = np.random.default_rng(seed)
    n = 21; times = np.linspace(-2, 0, n)
    sigma = np.r_[[30.]*3, [.5]*3, np.deg2rad([5,5,20]), [.03]*3, [.0003]*3, 2e-7, 1e-9]
    p = np.diag(sigma**2)
    true_r = ORIGIN+rng.normal(size=3)*30
    true_rot = NED@Rotation.from_euler('xyz', rng.uniform([-40,-40,-180], [40,40,180]), degrees=True).as_matrix()
    angle = np.array([.2,-.1,1.]) if scenario == 'small' else rng.normal(size=3)
    if scenario != 'small': angle = angle/np.linalg.norm(angle)*rng.uniform(60,170)
    nominal_rot = true_rot@Rotation.from_rotvec(np.deg2rad(angle)).as_matrix()
    q = Rotation.from_matrix(nominal_rot).as_quat()
    state = OscillatorState(ORIGIN, rng.normal(size=3)*.5, np.r_[q[3],q[:3]])
    ba = rng.normal(size=3)*.03; bg = rng.normal(size=3)*.0003
    omega = np.array([0,0,7.292115e-5])
    gravity = -3.986004418e14*true_r/np.linalg.norm(true_r)**3-np.cross(omega,np.cross(omega,true_r))
    acc = np.broadcast_to(true_rot.T@(-gravity)+ba, (n,3)).copy()
    gyro = np.broadcast_to(true_rot.T@omega+bg, (n,3)).copy()
    field = FIELD_E.copy()
    if scenario == 'poor_geometry': field = -gravity/np.linalg.norm(gravity)*50e-6 + NED[:,0]*.1e-6
    if scenario == 'moving':
        acc += np.sin(np.linspace(0, 4*np.pi, n))[:,None]*np.array([1.,.2,0])
        gyro += np.array([.02,0,0])
    if scenario == 'false_stationary': acc += true_rot.T@(NED@np.array([.8,0,0]))
    if scenario == 'subtle_false_stationary': acc += true_rot.T@(NED@np.array([.06,0,0]))
    if scenario == 'bias_mismatch':
        acc += 4*ba; gyro += 4*bg
        ba *= 5; bg *= 5
    acc += rng.normal(size=(n,3))*.02
    gyro += rng.normal(size=(n,3))*.0002
    rest = '' if scenario == 'unconfirmed_rest' else 'SYNTHETIC independent fixture contact'
    # False-stationary case intentionally violates this assertion, retained as failure.
    window = StaticWindow(times, acc, gyro, np.kron(np.eye(n), np.diag([.02**2]*3+[.0002**2]*3)),
        tuple(f'imu:{seed}:{i}' for i in range(n)), 'SYNTHETIC iid SI samples; fixed biases over two seconds', rest)
    calibration = MagneticCalibration(np.eye(3), [0]*3, np.eye(3), 'SYNTHETIC exact calibration assumption')
    reference = LocalMagneticReference(ORIGIN, field, np.zeros((3,3)), 100000, -10, 100,
                                      'SYNTHETIC field with nonzero declination; exact field assumption')
    model = MagnetometerModel(reference, calibration, MagneticChecks(20e-6,80e-6,8e-6))
    mag_true = true_rot.T@field
    raw = mag_true.copy()
    if scenario == 'norm_interference': raw *= 2
    if scenario in ('wrong_mounting','direction_interference'):
        axis = true_rot.T@(-gravity); axis /= np.linalg.norm(axis)
        raw = Rotation.from_rotvec(axis*np.deg2rad(25)).apply(raw)
    raw += rng.normal(size=3)*.5e-6
    m = model.prepare(state, Acquisition('mag',str(seed),'0',0,True), raw, np.eye(3)*(.5e-6)**2,
                      unit='T', interference_detected=scenario == 'flagged_interference')
    truth = dict(r=true_r, rotation=true_rot, ba=ba, bg=bg, mag=mag_true,
                 clock=rng.normal()*2e-7, drift=rng.normal()*1e-9)
    return state,p,window,model,m,truth,rng


def error(state, truth):
    return np.r_[truth['r']-state.position_e, -state.velocity_e,
        Rotation.from_matrix(rotation_matrix(state.quaternion_eb).T@truth['rotation']).as_rotvec(),
        truth['ba']-state.accel_bias_b, truth['bg']-state.gyro_bias_b,
        truth['clock']-state.frequency_offset, truth['drift']-state.frequency_drift]


def first_order(state, p, window, model, m):
    mean, noise, _, _ = window.statistics()
    if not m.valid: return None
    observation = Measurement(np.r_[mean,m.value], block_diag(noise,m.covariance),
                              ('m/s^2',)*3+('rad/s',)*3+('T',)*3, 'first-order', 0)
    def predict(s):
        r = rotation_matrix(s.quaternion_eb)
        f = r.T@(-AttitudeInitializer(POLICY).earth.effective_gravity(s.position_e))
        w = r.T@np.array([0,0,7.292115e-5]); b = model.predict(s,0)
        h = np.zeros((9,17)); h[:3,:3] = -r.T@gravity_gradient(s.position_e)
        h[:3,6:9] = skew(f); h[3:6,6:9] = skew(w); h[6:9,:15] = b.jacobian
        h[:3,9:12] = np.eye(3); h[3:6,12:15] = np.eye(3)
        return MeasurementPrediction(np.r_[f+s.accel_bias_b,w+s.gyro_bias_b,b.value],h,observation.units)
    return correct(state,p,observation,predict,state_time_s=0)


def trial(seed, scenario):
    state,p,window,model,m,t,rng = fixture(seed,scenario)
    result = AttitudeInitializer(POLICY).initialize(state,p,window,model,m)
    linear = first_order(state,p,window,model,m)
    row = dict(seed=seed, scenario=scenario, accepted=result['accepted'], reason=result['reason'],
        stationary_nis=result['stationary_nis'], stationary_dof=result['stationary_dof'],
        first_order_accepted=bool(linear and linear.accepted))
    if linear and linear.accepted:
        row['first_order_attitude_error_deg'] = float(np.rad2deg(np.linalg.norm(error(linear.state,t)[6:9])))
    if result['accepted']:
        s = result['state']; cov = result['joint_covariance']; e = error(s,t)
        rot = rotation_matrix(s.quaternion_eb)
        def heading(r):
            v = NED.T@r[:,0]; return np.arctan2(v[1],v[0])
        dh = heading(rot)-heading(t['rotation']); dh = np.arctan2(np.sin(dh),np.cos(dh))
        jac = np.empty(3)
        for k in range(3):
            step = np.eye(3)[k]*1e-5
            jac[k] = (heading(rot@Rotation.from_rotvec(step).as_matrix())-heading(rot@Rotation.from_rotvec(-step).as_matrix()))/(2e-5)
        # Independently drawn held-out vector means; never fitted or gated.
        omega = np.array([0,0,7.292115e-5]); r = t['r']
        g = -3.986004418e14*r/np.linalg.norm(r)**3-np.cross(omega,np.cross(omega,r))
        z = np.r_[t['rotation'].T@(-g)+t['ba'], t['rotation'].T@omega+t['bg'],t['mag']]
        _, wn, _, _ = window.statistics(); vn = block_diag(wn,np.eye(3)*(.5e-6)**2)
        z += rng.multivariate_normal(np.zeros(9),vn)
        f = rot.T@(-AttitudeInitializer(POLICY).earth.effective_gravity(s.position_e)); w = rot.T@omega
        b = model.predict(s,0)
        h = np.zeros((9,17)); h[:3,:3]=-rot.T@gravity_gradient(s.position_e)
        h[:3,6:9]=skew(f);h[3:6,6:9]=skew(w);h[6:9,:15]=b.jacobian
        h[:3,9:12]=np.eye(3);h[3:6,12:15]=np.eye(3)
        innovation=z-np.r_[f+s.accel_bias_b,w+s.gyro_bias_b,b.value]
        score=nees(e,cov); attitude_nees=nees(e[6:9],cov[6:9,6:9])
        row.update(attitude_error_deg=float(np.rad2deg(np.linalg.norm(e[6:9]))),
            heading_error_deg=float(np.rad2deg(dh)), heading_sigma_deg=float(np.rad2deg(np.sqrt(jac@cov[6:9,6:9]@jac))),
            accel_bias_error_mps2=float(np.linalg.norm(e[9:12])), gyro_bias_error_radps=float(np.linalg.norm(e[12:15])),
            nees17=score, nees_attitude=attitude_nees, joint_95=bool(score<chi2.ppf(.95,17)),
            attitude_95=bool(attitude_nees<chi2.ppf(.95,3)), heading_95=bool(abs(dh)<1.959964*np.sqrt(jac@cov[6:9,6:9]@jac)),
            heldout_nis9=nees(innovation,h@cov@h.T+vn), fit_statistic=result['fit_statistic'],
            error=e.tolist(), covariance=cov.tolist(), hypotheses=result['hypotheses'])
    return row


def summarize(rows):
    accepted = [r for r in rows if r['accepted']]
    summary = dict(trials=len(rows),accepted=len(accepted),reasons={k:sum(r['reason']==k for r in rows) for k in sorted({r['reason'] for r in rows})},
                   first_order_accepted=sum(r['first_order_accepted'] for r in rows))
    for key in ['attitude_error_deg','heading_error_deg','accel_bias_error_mps2','gyro_bias_error_radps',
                'nees17','nees_attitude','heldout_nis9','joint_95','attitude_95','heading_95','fit_statistic']:
        summary['mean_'+key] = float(np.mean([r[key] for r in accepted])) if accepted else None
    linear = [r['first_order_attitude_error_deg'] for r in rows if 'first_order_attitude_error_deg' in r]
    summary['first_order_mean_attitude_error_deg'] = float(np.mean(linear)) if linear else None
    summary['successful_within_5deg'] = sum(r['attitude_error_deg'] < 5 for r in accepted)
    if accepted:
        summary['mean_nees17_reference95'] = (chi2.ppf([.025,.975],17*len(accepted))/len(accepted)).tolist()
        summary['heading_rms_deg'] = float(np.sqrt(np.mean([r['heading_error_deg']**2 for r in accepted])))
        for key in ['joint_95','attitude_95','heading_95']:
            interval=binomtest(sum(r[key] for r in accepted),len(accepted)).proportion_ci()
            summary[key+'_exact_binomial95']=[float(interval.low),float(interval.high)]
    return summary


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='docs/stage72_v1');parser.add_argument('--trials',type=int,default=50)
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    summaries={}
    for i,scenario in enumerate(['small','large','moving','unconfirmed_rest','poor_geometry','norm_interference',
                               'flagged_interference','wrong_mounting','direction_interference','false_stationary',
                               'subtle_false_stationary','bias_mismatch']):
        rows=[trial(720000+1000*i+k,scenario) for k in range(args.trials)]
        with (out/(scenario+'.json')).open('x') as f:json.dump(rows,f,indent=2,allow_nan=False)
        summaries[scenario]=summarize(rows);print(scenario,summaries[scenario],flush=True)
    with (out/'summary.json').open('x') as f:json.dump(summaries,f,indent=2,allow_nan=False)
    (out/'protocol.json').write_text(json.dumps(dict(trials_per_group=args.trials,
        synthetic=True, velocity_prior='independent sampled nominal velocity errors, true stationary velocity zero',
        static_samples=21, duration_s=2, accel_sample_sigma_mps2=.02, gyro_sample_sigma_radps=.0002,
        magnetic_sigma_t=.5e-6, accel_bias_sigma_mps2=.03, gyro_bias_sigma_radps=.0003,
        policy=POLICY.__dict__),indent=2))


if __name__=='__main__':main()
