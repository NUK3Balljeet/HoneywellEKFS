"""Holdout Monte Carlo around the existing Family 1 and production EKF APIs."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import json
from pathlib import Path
import warnings

import numpy as np
from scipy.stats import chi2
from validate_family1_ekf import (
    ROOT, Rotation, Parameters, NominalState, ProcessNoise,
    NoiseDensity, ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT,
    analyze, digest, encode, gyro_initialization, ideal_imu, ImuSample, nees,
    predict_with_covariance, prepare_geometry, rotation_matrix, run,
    scaled_min_eigenvalue, subtract_bias, synthetic_world, trajectory_inputs,
)
from honeywell_nav.doppler import DopplerModel, SatelliteState
from honeywell_nav.oscillator import FrequencyNoise
from honeywell_nav.simulation.truth import ORIGIN, NED, OMEGA, MU
from honeywell_nav.state import OscillatorState

OFFSET = 100000
MOUNT = Rotation.from_euler("z", 35, degrees=True).as_matrix()
MASK = np.diag([1., 0., 0.])
INERTIAL = {
    "stationary_30": ("stationary", 30, 0.),
    "velocity_30": ("velocity", 30, 0.),
    "accelerating_30": ("accelerating", 30, 0.),
    "turning_30": ("turning", 30, 0.),
    "combined_30": ("combined", 30, 0.),
    "combined_120_transfer_stress": ("combined", 120, 3.),
}
# Duration, receiver initial offset mean in ppb, offset draw SD, drift mean
# in ppb/s, drift draw SD, offset/drift filter SDs, Doppler SD, transmitter SD
# in ppb, oscillator diffusion multiplier, dropout probability, geometry.
RF = {
    "matched": (20, 0, 200, 0, 1, 200, 1, 1, .2, 1, 0, "all"),
    "offset_prior_mismatch": (20, 500, 50, 2, .5, 200, 1, 1, .2, 1, 0, "all"),
    "overconfident_500ppb": (20, 500, 0, 2, 0, 5, 1, 1, .2, 1, 0, "all"),
    "dropout_poor_geometry": (20, 0, 200, 0, 2, 200, 2, 5, 5, 5, .5, "poor_pair"),
}
OBS = ("all", "constants", "trends", "single", "intermittent", "stationary")
_CONTEXT = None


def quaternion(matrix):
    q = Rotation.from_matrix(matrix).as_quat()
    return np.r_[q[3], q[:3]]


def navigation_truth(t, kind):
    """Additional analytic ECEF fixtures. Combined uses repository truth."""
    if kind == "combined":
        from honeywell_nav.simulation.truth import trajectory
        return trajectory(t, "moving")
    t = np.asarray(t)
    local = np.zeros((len(t), 3))
    velocity, acceleration = local.copy(), local.copy()
    if kind == "velocity":
        local[:, 0], velocity[:, 0] = 4*t, 4
    elif kind == "accelerating":
        local[:, 0], velocity[:, 0], acceleration[:, 0] = .075*t*t, .15*t, .15
    yaw = .025*t if kind == "turning" else 0*t
    n, e, down = NED.T
    x = np.cos(yaw[:, None])*n + np.sin(yaw[:, None])*e
    y = np.cross(down, x)
    r, v, a = ORIGIN+local@NED.T, velocity@NED.T, acceleration@NED.T
    gravity = -MU*r/np.linalg.norm(r, axis=1)[:, None]**3-np.cross(OMEGA, np.cross(OMEGA, r))
    return r, v, a, np.stack((x, y, np.broadcast_to(down, x.shape)), axis=2), a-gravity+2*np.cross(OMEGA, v)


def inertial_fixture(kind, duration, dt):
    t = np.arange(round(duration/dt)+1)*dt
    r, v, _, att, _ = navigation_truth(t, kind)
    mid = t[:-1]+dt/2
    if kind == "combined":
        f, g = ideal_imu(mid, "moving")
    else:
        _, _, _, rotation, force = navigation_truth(mid, kind)
        f = np.einsum("nji,nj->ni", rotation, force)
        g = np.einsum("nji,j->ni", rotation, OMEGA)
        if kind == "turning":
            g[:, 2] += .025
    return r, v, att, f, g


def inertial_trial(spec, seed):
    key, _, shift_sigma = INERTIAL[spec]
    p, (r,v,rot,f,g), candidate, fit = _CONTEXT["inertial"][spec]
    rng = np.random.default_rng(seed)
    # One specified truth law for a paired comparison. A and B/D intentionally
    # use different beliefs. Initial nuisance terms remain fixed across steps.
    background = .0003
    common = fit + np.eye(3)*(7.292115e-5)**2
    a_sigma = .02
    sig = np.r_[[1.]*3, [.05]*3, [np.deg2rad(.5)]*3, [a_sigma]*3]
    e = rng.normal(size=12)*sig
    true_bias = MOUNT @ rng.multivariate_normal(candidate, common + np.eye(3)*(shift_sigma*background)**2)
    sigma_a = p.accel_density_mps2_per_sqrt_hz / np.sqrt(p.dt_s)
    sigma_g = p.gyro_density_radps_per_sqrt_hz / np.sqrt(p.dt_s)
    force = f + rng.normal(size=f.shape)*sigma_a
    angular = g + true_bias + rng.normal(size=g.shape)*sigma_g
    noise = ProcessNoise(NoiseDensity(p.accel_density_mps2_per_sqrt_hz, ACCEL_UNIT),
                         NoiseDensity(p.gyro_density_radps_per_sqrt_hz, GYRO_UNIT),
                         NoiseDensity(0., ACCEL_BIAS_UNIT), NoiseDensity(0., GYRO_BIAS_UNIT))
    x_cov = MASK@common@MASK + (np.eye(3)-MASK)*background**2
    trials = {}
    end_states = {}
    for label, bias, prior, precorrect in [
        ("A", np.zeros(3), np.eye(3)*background**2, False),
        ("B", MASK@candidate, x_cov, True), ("C", candidate, common, True),
        ("D", MASK@candidate, x_cov, False),
    ]:
        b, body_prior = gyro_initialization(bias, prior, MOUNT)
        offset = b if precorrect else np.zeros(3)
        initial = b-offset
        state = NominalState(r[0]+e[:3], v[0]+e[3:6],
                             quaternion(rot[0]@Rotation.from_rotvec(e[6:9]).as_matrix()), e[9:12], initial)
        covariance = np.diag(np.r_[sig**2, np.ones(3)])
        covariance[12:,12:] = body_prior
        sum_squares = np.zeros(3)
        minimum, max_asym, norm_error = 1., 0., 0.
        checkpoints = []
        for i, (a, w) in enumerate(zip(force, angular), 1):
            pred = predict_with_covariance(state, covariance, ImuSample(a, subtract_bias(w, offset)),
                                           p.dt_s, noise, max_step_s=p.dt_s)
            state, covariance = pred.state, pred.covariance
            attitude = Rotation.from_matrix(rotation_matrix(state.quaternion_eb).T @ rot[i]).as_rotvec()
            err = np.r_[r[i]-state.position_e, v[i]-state.velocity_e, attitude,
                        -state.accel_bias_b, true_bias-state.gyro_bias_b-offset]
            sum_squares += [attitude@attitude, err[3:6]@err[3:6], err[:3]@err[:3]]
            minimum = min(minimum, scaled_min_eigenvalue(covariance))
            max_asym = max(max_asym, np.max(np.abs(covariance-covariance.T)))
            norm_error = max(norm_error, abs(np.linalg.norm(state.quaternion_eb)-1))
            if label in ("B", "D"):
                checkpoints.append((state.as_vector()[:13], covariance))
        trials[label] = metrics(err, covariance, minimum, max_asym, norm_error)
        trials[label]["time_mse"] = sum_squares/len(force)
        if checkpoints:
            end_states[label] = checkpoints
    delta = [max(np.max(np.abs(a[k]-b[k])) for a,b in zip(end_states["B"],end_states["D"]))
             for k in (0,1)]
    return dict(cases=trials, max_B_D_navigation_difference=delta[0], max_B_D_covariance_difference=delta[1])


def metrics(error, covariance, eigen_min, asymmetry, quaternion_error):
    return dict(error=error, covariance=covariance, nees=nees(error,covariance),
                position_error_m=np.linalg.norm(error[:3]), velocity_error_mps=np.linalg.norm(error[3:6]),
                attitude_error_deg=np.rad2deg(np.linalg.norm(error[6:9])),
                gyro_error_radps=np.linalg.norm(error[12:15]), scaled_min_eigenvalue=eigen_min,
                symmetry_max_abs=asymmetry, quaternion_norm_error=quaternion_error)


def rf_trial(spec, seed):
    p, geom, inputs = _CONTEXT["rf"]
    duration, mean, spread, dmean, dspread, prior, dprior, hz, tx, diffusion, dropout, shape = RF[spec]
    p = replace(p, oscillator_sigma_fractional=prior*1e-9, oscillator_drift_sigma_per_s=dprior*1e-9,
                doppler_sigma_hz=hz, transmitter_sigma_fractional=tx*1e-9,
                oscillator_rw_per_sqrt_s=p.oscillator_rw_per_sqrt_s*diffusion,
                oscillator_drift_rw_per_s_per_sqrt_s=p.oscillator_drift_rw_per_s_per_sqrt_s*diffusion)
    world = synthetic_world(p, inputs, geom, seed=seed, profile="baseline")
    rng = np.random.default_rng(np.random.SeedSequence([seed, 10]))
    # Keep random-walk increments and independent transmitter draws. Replace
    # first-epoch clock terms by scenario-defined draws.
    y0 = (mean + spread*rng.normal())*1e-9
    d0 = (dmean + dspread*rng.normal())*1e-9
    dd = d0-world["d"][0]
    dy = y0-world["y"][0] + dd*inputs.times
    idx = np.rint(geom["times_s"]/p.dt_s).astype(int)
    world["y"] += dy
    world["d"] += dd
    world["rf"] -= p.synthetic_carrier_hz*dy[idx,None]
    if shape == "poor_pair":
        allow = np.zeros(len(geom["norad_ids"]), dtype=bool)
        allow[geom["poor_pair_indices"]] = True
        world["present"] &= allow
    world["present"] &= rng.random(world["present"].shape) >= dropout
    sigma = np.r_[[100.]*3, [p.velocity_prior_sigma_mps]*3, np.deg2rad([2,2,5]),
                  [.015]*3, [.00015]*3, prior*1e-9, dprior*1e-9]
    initial_error = rng.normal(size=17)*sigma
    initial_error[15:] = [-y0, -d0]
    result = run(p, geom, world, configuration="full", initial_horizontal_error_m=0.,
                 initial_error_vector=initial_error, initial_prior_covariance=np.diag(sigma**2),
                 diagnostics=True)
    history = result["history"]
    end = history[-1]
    if result["summary"]["failure"]:
        return dict(failure=result["summary"]["failure"], elapsed_s=end["time_s"])
    cov = np.array(end["covariance"])
    stats = metrics(np.array(end["error_vector"]), cov,
                    min(scaled_min_eigenvalue(np.array(x["covariance"])) for x in history),
                    max(np.max(np.abs(np.array(x["covariance"])-np.array(x["covariance"]).T)) for x in history),
                    max(abs(np.linalg.norm(x["nominal_state"][6:10])-1) for x in history))
    rf = [x for x in result["innovations"] if x["sensor"] == "doppler"]
    return dict(stats=stats, initial_offset_ppb=y0*1e9, initial_drift_ppb_s=d0*1e9,
                available_epochs=len(rf), accepted_epochs=sum(x["accepted"] for x in rf),
                first_nis_dof=[rf[0]["nis"],rf[0]["dof"]] if rf else None,
                nis_total=sum(x["nis"] for x in rf), dof_total=sum(x["dof"] for x in rf),
                innovation_sum_sq=sum(np.dot(x["innovation"],x["innovation"]) for x in rf),
                warning_counts=result["summary"]["roundoff_warnings"],
                minimum_reported_scaled_negative_eigenvalue=result["summary"]["minimum_reported_scaled_negative_eigenvalue"],
                unexpected_warnings=result["summary"]["unexpected_warnings"])


def init(context):
    global _CONTEXT
    _CONTEXT = context


def worker(task):
    domain, scenario, seed = task
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always", RuntimeWarning)
        try:
            value = inertial_trial(scenario, seed) if domain=="inertial" else rf_trial(scenario, seed)
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            value = dict(failure=f"{type(exc).__name__}: {exc}")
    counts = Counter(str(w.message).split(" has roundoff-scale")[0] for w in messages)
    examples = sorted({str(w.message) for w in messages})
    negatives = [float(s.split("eigenvalue ")[1].split(";")[0]) for s in examples
                 if "roundoff-scale negative eigenvalue" in s]
    return dict(seed=seed, domain=domain, scenario=scenario, **value,
                external_warning_counts=dict(counts), warning_examples=examples[:5],
                external_minimum_reported_eigenvalue=min(negatives, default=0.))



def build_context(root, dt):
    source = root/"docs/family1_ekf_validation/results.json"
    raw = json.loads(source.read_text(encoding="utf-8"))
    candidate = np.array(raw["v5"][0]["estimate_radps"])
    fit = np.array(raw["v5"][0]["groups"]["training"]["mean_covariance_rad2ps2"]["5"])
    context = {"inertial": {}}
    for name, (kind, duration, _) in INERTIAL.items():
        p = Parameters(duration_s=duration, dt_s=dt,
                       magnetic_hz=1, pressure_hz=1)
        context["inertial"][name] = (p, inertial_fixture(kind, duration, dt), candidate, fit)
    p = Parameters(duration_s=20, dt_s=.5, synthetic_carrier_hz=1_625_800_000.)
    geometry = prepare_geometry(p, root/"tests/data/orbits")
    context["rf"] = p, geometry, trajectory_inputs(p, "moving", geometry)
    return context, digest(source)


def trial_file(output, context, count, workers, offset):
    tasks = [(domain, scenario, offset+10000*k+i)
             for k, (domain, scenario) in enumerate(
                 [("inertial", s) for s in INERTIAL]+[("rf", s) for s in RF])
             for i in range(count)]
    with ProcessPoolExecutor(max_workers=workers, initializer=init, initargs=(context,)) as executor:
        with (output/"trials.jsonl").open("x", encoding="utf-8") as stream:
            for i, result in enumerate(executor.map(worker, tasks, chunksize=4), 1):
                stream.write(json.dumps(result, default=encode, allow_nan=False, separators=(",",":"))+"\n")
                if i % count == 0:
                    print(f"{i}/{len(tasks)} {result['scenario']}", flush=True)
                    stream.flush()


def launch():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--trials", type=int, default=200)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--dt", type=float, choices=[.5, 1.], default=1.)
    args = parser.parse_args()
    if not 2 <= args.trials <= 10000:
        parser.error("trials must be in [2, 10000]")
    args.output.mkdir(parents=True, exist_ok=False)
    context, sha = build_context(ROOT, args.dt)
    trial_file(args.output, context, args.trials, args.workers, 1000 if args.development else OFFSET)
    manifest = dict(trials_per_scenario=args.trials, dt_s=args.dt, prior_results_sha256=sha,
                    development=args.development, inertial=INERTIAL, rf=RF,
                    geometry_epoch=context["rf"][1]["epoch_utc"], geometry_tle_sha256=context["rf"][1]["tle_sha256"],
                    inertial_parameters={k:asdict(v[0]) for k,v in context["inertial"].items()},
                    rf_parameters=asdict(context["rf"][0]))
    (args.output/"manifest.json").write_text(json.dumps(manifest, indent=2, default=encode), encoding="utf-8")


if __name__ == "__main__":
    launch()
