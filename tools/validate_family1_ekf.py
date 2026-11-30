"""Offline Family 1 transfer, inertial covariance and Doppler validation."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from honeywell_nav.covariance import predict_with_covariance
from honeywell_nav.family1 import fractional_frequency, gyro_initialization, subtract_bias
from honeywell_nav.family1.__main__ import DEFAULT_INPUTS, encode
from honeywell_nav.family1.imu import digest, load, rms
from honeywell_nav.family1.rf import replay
from honeywell_nav.ins import ImuSample
from honeywell_nav.observability import analyze
from honeywell_nav.process_noise import (
    ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT, NoiseDensity, ProcessNoise,
)
from honeywell_nav.quaternion import rotation_matrix
from honeywell_nav.simulation.config import Parameters
from honeywell_nav.simulation.consistency import nees
from honeywell_nav.simulation.experiment import run
from honeywell_nav.simulation.orbits import prepare_geometry
from honeywell_nav.simulation.truth import ideal_imu, synthetic_world, trajectory, trajectory_inputs
from honeywell_nav.state import NominalState

AXES = ("uncorrected", "x_only", "xyz")


def hac_covariance(means, slots, lag):
    """Bartlett HAC covariance of equally weighted observed window means."""
    means, slots = np.asarray(means), np.asarray(slots)
    if len(means) < 2 or len(means) != len(slots) or np.any(np.diff(slots) <= 0) or lag < 0:
        raise ValueError("At least two ordered windows and a nonnegative lag required")
    grid = np.zeros((slots[-1] - slots[0] + 1, means.shape[1]))
    grid[slots - slots[0]] = means - means.mean(axis=0)
    covariance = grid.T @ grid
    for k in range(1, min(lag + 1, len(grid))):
        lagged = grid[k:].T @ grid[:-k]
        covariance += (1 - k / (lag + 1)) * (lagged + lagged.T)
    return covariance / (len(means) * (len(means) - 1))


def cross_recording(root, frozen):
    records = []
    for path, record in zip(DEFAULT_INPUTS, frozen, strict=True):
        path = root / path
        if digest(path) != record["sha256"]:
            raise ValueError(f"Frozen window provenance mismatch for {path}")
        data, _, _ = load(path)
        gyro = np.deg2rad(np.column_stack([data["g"+a] for a in "xyz"]))
        fields = np.column_stack([data[k] for k in ("temperature_c", "roll_deg", "pitch_deg")])
        groups = {}
        for group in ("training", "same_pose_holdout", "different_pose_diagnostic"):
            windows = [(i, w) for i, w in enumerate(record["window_audit"]) if w["usage"] == group]
            if not windows:
                continue
            slices = [slice(w["first_row"], w["last_row"]+1) for _, w in windows]
            means = np.array([gyro[s].mean(axis=0) for s in slices])
            aux = np.array([fields[s].mean(axis=0) for s in slices])
            slots = np.array([i for i, _ in windows])
            samples = np.concatenate([gyro[s] for s in slices])
            covariance = {lag: hac_covariance(means, slots, lag) for lag in (0, 5, 15)}
            correlation = [None if np.ptp(aux[:, k]) < 1e-10 else np.corrcoef(means[:, 0], aux[:, k])[0, 1]
                           for k in range(aux.shape[1])]
            groups[group] = dict(means_radps=means, slots=slots,
                                 mean_covariance_rad2ps2=covariance,
                                 window_p05_p95_radps=np.percentile(means, [5, 95], axis=0),
                                 auxiliary_range=[aux.min(axis=0), aux.max(axis=0)],
                                 x_correlation_with_temperature_roll_pitch=correlation,
                                 sample_mean_radps=samples.mean(axis=0),
                                 sample_second_moment_rad2ps2=np.mean(samples**2, axis=0))
        if not np.allclose(groups["training"]["means_radps"], record["gyro"]["block_means"], atol=1e-13, rtol=0):
            raise ValueError("Frozen training means failed replay")
        records.append(dict(name=path.stem, sha256=record["sha256"], groups=groups,
                            estimate_radps=np.asarray(record["gyro"]["mean"]),
                            reference_epoch_host_received=record["reference_epoch_host_received"],
                            first_training_loop_elapsed_s=record["first_training_loop_elapsed_s"],
                            gyro_status_counts=record["magnetometer"]["cal_counts"]["cal_gyro"]))
    transfer = []
    for source, target in ((records[0], records[1]), (records[1], records[0]),
                           (records[0], records[0]), (records[1], records[1])):
        hold = target["groups"]["same_pose_holdout"]
        raw = hold["sample_mean_radps"]
        bias = source["estimate_radps"]
        correction = np.array([np.zeros(3), bias * [1, 0, 0], bias])
        summary = {key: dict(mean_radps=raw - delta,
                             rms_radps=np.sqrt(hold["sample_second_moment_rad2ps2"] - 2*delta*raw + delta**2))
                   for key, delta in zip(AXES, correction)}
        transfer.append(dict(source=source["name"], target=target["name"], modes=summary,
                             heldout_window_mean_covariance_rad2ps2=hold["mean_covariance_rad2ps2"][5]))
    return records, transfer


def scaled_min_eigenvalue(p):
    sigma = np.sqrt(np.diag(p))
    return np.linalg.eigvalsh(p / np.outer(sigma, sigma))[0]


def inertial_replay(records):
    """Controlled 15-state propagation. There are no aiding observations."""
    p = Parameters(duration_s=30.)
    dt = p.dt_s
    times = np.arange(round(p.duration_s / dt)+1) * dt
    r, v, _, att, _ = trajectory(times, "moving")
    force, rate = ideal_imu(times[:-1] + dt/2, "moving")
    # Deliberately non-identity fixture; it is not the V5 mounting.
    sensor_to_body = Rotation.from_euler("z", 35, degrees=True).as_matrix()
    source, target = records
    candidate = source["estimate_radps"]
    bias_truth = sensor_to_body @ target["estimate_radps"]
    # Stress scale, not a certified hardware prior. HAC measures fit error.
    # Run-to-run difference and Earth-rate scale probe transfer uncertainty.
    fit_cov = source["groups"]["training"]["mean_covariance_rad2ps2"][5]
    transfer_cov = np.diag((candidate-target["estimate_radps"])**2 + (7.292115e-5)**2)
    shared = fit_cov + transfer_cov
    keep_x = np.diag([1., 0., 0.])
    x_prior = keep_x @ shared @ keep_x + (np.eye(3)-keep_x)*p.gyro_bias_prior_sigma_radps**2
    base_prior = np.eye(3)*p.gyro_bias_prior_sigma_radps**2
    noise = ProcessNoise(NoiseDensity(p.accel_density_mps2_per_sqrt_hz, ACCEL_UNIT),
                         NoiseDensity(p.gyro_density_radps_per_sqrt_hz, GYRO_UNIT),
                         NoiseDensity(p.accel_bias_rw_mps2_per_sqrt_s, ACCEL_BIAS_UNIT),
                         NoiseDensity(0., GYRO_BIAS_UNIT))
    rng = np.random.default_rng(1701)
    force = force + rng.normal(size=force.shape)*p.accel_density_mps2_per_sqrt_hz/np.sqrt(dt)
    rate = rate + bias_truth + rng.normal(size=rate.shape)*p.gyro_density_radps_per_sqrt_hz/np.sqrt(dt)
    q = Rotation.from_matrix(att[0]).as_quat()
    configurations = {}
    for label, bias, cov, pre in [
        ("A", np.zeros(3), base_prior, False), ("B", keep_x @ candidate, x_prior, True),
        ("C", candidate, shared, True), ("D", keep_x @ candidate, x_prior, False),
    ]:
        body, body_cov = gyro_initialization(bias, cov, sensor_to_body)
        offset = body if pre else np.zeros(3)
        initial = body - offset
        state = NominalState(r[0], v[0], np.r_[q[3], q[:3]], gyro_bias_b=initial)
        covariance = np.diag(np.r_[[.1**2]*3, [.01**2]*3, [np.deg2rad(.01)**2]*3, [.01**2]*3, [1.]*3])
        covariance[12:15, 12:15] = body_cov
        history = []
        for i, time in enumerate(times):
            angle = Rotation.from_matrix(rotation_matrix(state.quaternion_eb).T @ att[i]).as_rotvec()
            effective_bias = state.gyro_bias_b + offset
            error = np.r_[r[i]-state.position_e, v[i]-state.velocity_e, angle,
                          -state.accel_bias_b, bias_truth-effective_bias]
            history.append(dict(time_s=time, attitude_error_deg=np.rad2deg(np.linalg.norm(angle)),
                                velocity_error_mps=np.linalg.norm(error[3:6]),
                                position_error_m=np.linalg.norm(error[:3]),
                                effective_bias_radps=effective_bias, bias_error_radps=error[12:15],
                                sigma=np.sqrt(np.diag(covariance)), nees=nees(error, covariance),
                                scaled_min_eigenvalue=scaled_min_eigenvalue(covariance),
                                state=state.as_vector(), covariance=covariance))
            if i < len(rate):
                prediction = predict_with_covariance(state, covariance,
                    ImuSample(force[i], subtract_bias(rate[i], offset)), dt, noise, max_step_s=dt)
                state, covariance = prediction.state, prediction.covariance
        configurations[label] = dict(history=history, initial_state_bias_radps=initial,
                                     measurement_subtraction_radps=offset, body_prior_covariance=body_cov)
    b, d = (configurations[k]["history"] for k in ("B", "D"))
    return dict(configurations=configurations, sensor_to_body=sensor_to_body,
                truth_gyro_bias_body_radps=bias_truth, seed=1701, dt_s=dt,
                aiding_observability_rank=0,
                max_B_D_covariance_difference=max(np.max(np.abs(x["covariance"]-y["covariance"])) for x,y in zip(b,d)),
                max_B_D_navigation_difference=max(np.max(np.abs(x["state"][:13]-y["state"][:13])) for x,y in zip(b,d)),
                prior_covariance_components=dict(fit=fit_cov, stress_transfer=transfer_cov))


def clock_observability(times, present):
    """Known geometry upper bound on clock/track identifiability."""
    n = present.shape[1]
    active = present.any(axis=0)
    tracks = np.eye(n)[:, active]
    n = int(active.sum())
    results = {}
    for mode in ("known_tx", "free_tx_constants", "free_tx_trends"):
        rows = []
        for time, mask in zip(times[1:], present[1:]):
            h = np.tile([-1., -time], (mask.sum(), 1))
            if mode != "known_tx":
                h = np.column_stack((h, tracks[mask]))
            if mode == "free_tx_trends":
                h = np.column_stack((h, time*tracks[mask]))
            if len(h):
                rows.append(h)
        width = rows[0].shape[1]
        design = np.vstack(rows)
        scale = np.r_[[1., 1/times[-1]], np.ones(width-2)]
        if mode == "free_tx_trends":
            scale[-n:] /= times[-1]
        report = analyze([design], [np.eye(width)], [np.eye(len(design))], scale)
        results[mode] = dict(rank=report.rank, dimension=width,
                             singular_values=report.singular_values, tolerance=report.relative_tolerance,
                             state_scales=scale, scaled_right_nullspace=report.nullspace)
    return results


def oscillator_replay(root):
    p = Parameters(duration_s=20., synthetic_carrier_hz=1_625_800_000.)
    geometry = prepare_geometry(p, root / "tests/data/orbits")
    inputs = trajectory_inputs(p, "moving", geometry)
    original = synthetic_world(p, inputs, geometry, seed=1702, profile="baseline")
    times = geometry["times_s"]
    indices = np.rint(times / p.dt_s).astype(int)
    sweep = []
    for offset_ppm, drift_ppb_s, prior_ppb in [(0, 0, 200), (.10, 0, 200), (-.10, 0, 200),
                                               (0, 2, 200), (0, -2, 200), (.50, 2, 200),
                                               (.50, 2, 5)]:
        # Replace only the initial oscillator terms. Preserve the existing
        # generator's random-walk realizations and all other sensor draws.
        dy = offset_ppm*1e-6 - original["y"][0]
        dd = drift_ppb_s*1e-9 - original["d"][0]
        perturbation = dy + dd*inputs.times
        delta_hz = -p.synthetic_carrier_hz * perturbation[indices]
        if not np.allclose(-fractional_frequency(delta_hz, p.synthetic_carrier_hz), perturbation[indices]):
            raise RuntimeError("Receiver frequency sign or units mismatch")
        world = dict(original, y=original["y"] + perturbation, d=original["d"] + dd,
                     rf=original["rf"] + delta_hz[:, None])
        result = run(replace(p, oscillator_sigma_fractional=prior_ppb*1e-9),
                     geometry, world, configuration="full", initial_horizontal_error_m=0,
                     diagnostics=True, initial_attitude_error_deg=(0, 0, 0))
        if result["summary"]["failure"]:
            raise RuntimeError(result["summary"]["failure"])
        rf = [row for row in result["innovations"] if row["sensor"] == "doppler"]
        history = []
        for row in result["history"]:
            covariance = np.array(row["covariance"])
            index = round(row["time_s"]/p.dt_s)
            history.append(dict(time_s=row["time_s"], position_error_m=row["position_error_m"],
                                velocity_error_mps=row["velocity_error_mps"],
                                heading_error_deg=row["heading_error_deg"],
                                offset_truth_ppb=world["y"][index]*1e9,
                                drift_truth_ppb_per_s=world["d"][index]*1e9,
                                offset_error_ppb=row["clock_offset_error"]*1e9,
                                drift_error_ppb_per_s=row["clock_drift_error_per_s"]*1e9,
                                offset_sigma_ppb=row["clock_offset_sigma"]*1e9,
                                drift_sigma_ppb_per_s=np.sqrt(covariance[16,16])*1e9,
                                scaled_min_eigenvalue=scaled_min_eigenvalue(covariance),
                                nees_17=row["nees_17"]))
        innovations = np.array([value for row in rf for value in row["innovation"]])
        sweep.append(dict(offset_ppm=offset_ppm, drift_ppb_per_s=drift_ppb_s, prior_sigma_ppb=prior_ppb,
                          history=history, doppler_updates=len(rf), accepted=sum(row["accepted"] for row in rf),
                          prefit_rms_hz=rms(innovations), doppler_innovations=rf,
                          per_dof_nis=sum(row["nis"] for row in rf)/sum(row["dof"] for row in rf),
                          full_observability=result["summary"]["observability"],
                          instant_velocity_clock_rank=result["rf_geometry"]))
    sensor_model = dict(reference_carrier_hz=p.synthetic_carrier_hz, doppler_rx_sign=-1,
                        range_rate_source="existing independent centered range differences",
                        synthetic_parameters=asdict(p), geometry_epoch=geometry["epoch_utc"],
                        geometry_ids=geometry["norad_ids"], seed=1702,
                        geometry_tle_sha256=geometry["tle_sha256"],
                        initial_clock_estimate_fractional=0, initial_drift_estimate_per_s=0)
    physics = [
        dict(offset_ppm=case["offset_ppm"], drift_ppb_per_s=case["drift_ppb_per_s"],
             rx_term_initial_hz=-p.synthetic_carrier_hz*case["offset_ppm"]*1e-6,
             rx_term_end_hz=-p.synthetic_carrier_hz*(case["offset_ppm"]*1e-6
                 +p.duration_s*case["drift_ppb_per_s"]*1e-9))
        for case in sweep]
    return dict(scenarios=sweep, model=sensor_model, rx_only_doppler_sensitivity=physics,
                clock_observability_known_geometry=clock_observability(times, original["present"]))


def plot_all(folder, records, transfer, imu, rf):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 1, figsize=(11, 8), layout="constrained")
    for record in records:
        for group, data in record["groups"].items():
            y = np.rad2deg(data["means_radps"][:, 0])
            axes[0].plot(data["slots"]/60, y, ".", ms=4, label=record["name"][-6:]+" "+group)
    axes[0].set(xlabel="MCU elapsed (h)", ylabel="60 s x-axis mean (deg/s)", title="V5 apparent gyro zero by frozen window")
    axes[0].legend(ncol=2, fontsize=8)
    labels = ["Long to early", "Early to long", "Long within", "Early within"]
    for k, mode in enumerate(AXES):
        x = np.arange(len(transfer)) + (k-1)*.23
        axes[1].bar(x, [np.rad2deg(row["modes"][mode]["mean_radps"][0]) for row in transfer],
                    width=.22, label=mode)
    axes[1].axhline(0, color="black", linewidth=.7)
    axes[1].set(xticks=np.arange(len(labels)), xticklabels=labels, ylabel="Held-out x mean (deg/s)")
    axes[1].legend()
    fig.savefig(folder/"v5_gyro_transfer.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained")
    for ax, row, title in zip(axes, transfer, labels):
        for k, mode in enumerate(AXES):
            ax.bar(np.arange(3)+(k-1)*.24, np.rad2deg(row["modes"][mode]["mean_radps"]), width=.23, label=mode)
        ax.set(xticks=range(3), xticklabels=list("XYZ"), title=title, ylabel="Held-out mean (deg/s)")
        ax.axhline(0, linewidth=.7, color="black")
    axes[0].legend()
    fig.savefig(folder/"v5_cross_axis_comparison.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout="constrained", sharex=True)
    metrics = (("attitude_error_deg", "Attitude error (deg)"), ("velocity_error_mps", "Velocity error (m/s)"),
               ("position_error_m", "Position error (m)"), ("nees", "NEES (15 states)"),
               ("scaled_min_eigenvalue", "Min. eigenvalue of scaled P"))
    for label, case in imu["configurations"].items():
        h = case["history"]
        t = [r["time_s"] for r in h]
        for ax, (key, unit) in zip(axes.flat, metrics):
            ax.plot(t, [r[key] for r in h], label=label, linestyle="--" if label=="D" else "-")
            ax.set(xlabel="Synthetic time (s)", ylabel=unit)
        axes.flat[-1].plot(t, [np.linalg.norm(r["bias_error_radps"])*1e6 for r in h], label=label)
    axes.flat[-1].set(xlabel="Synthetic time (s)", ylabel="Gyro-bias error norm (µrad/s)")
    axes.flat[0].legend()
    fig.suptitle("Synthetic 15-state replay without aiding")
    fig.savefig(folder/"synthetic_inertial_ekf.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    for row in rf["scenarios"]:
        h = row["history"]
        t = [r["time_s"] for r in h]
        label = f'{row["offset_ppm"]:+g} ppm, {row["drift_ppb_per_s"]:+g} ppb/s · σ {row["prior_sigma_ppb"]} ppb'
        for ax, key, unit in zip(axes.flat, ("offset_error_ppb", "drift_error_ppb_per_s", "position_error_m"),
                                 ("Receiver frequency error (ppb)", "Frequency drift error (ppb/s)", "Position error (m)")):
            ax.plot(t, [r[key] for r in h], label=label)
            ax.set(xlabel="Synthetic time (s)", ylabel=unit)
        logs = row["doppler_innovations"]
        axes.flat[-1].semilogy([x["time_s"] for x in logs], [x["nis"]/x["dof"] for x in logs], label=label)
    axes.flat[-1].set(xlabel="Synthetic time (s)", ylabel="Doppler NIS per degree of freedom")
    axes.flat[0].legend(fontsize=7, ncol=2)
    fig.suptitle("Synthetic 17-state receiver offset and drift sensitivity")
    fig.savefig(folder/"synthetic_oscillator_sensitivity.png", dpi=140)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = ROOT / "docs/family1/results.json"
    frozen = json.loads(source.read_text(encoding="utf-8"))
    records, transfer = cross_recording(ROOT, frozen["imu"])
    imu = inertial_replay(records)
    rf = oscillator_replay(ROOT)
    archived, _ = replay(ROOT)
    plot_all(args.output, records, transfer, imu, rf)
    results = dict(schema_version=1, frozen_calibration_sha256=digest(source), v5=records,
                   real_gyro_transfer=transfer, synthetic_15_state=imu, synthetic_17_state=rf,
                   october_archived_replay=archived, production_admitted=False,
                   disposition={
                       "gyro_x": "conditionally usable for offline replay",
                       "gyro_yz_and_xyz": "diagnostic only",
                       "gyro_accel_noise_and_covariance": "diagnostic only",
                       "accel_norm_and_fused_gravity": "diagnostic only",
                       "accelerometer_axis_bias_and_scale": "blocked pending independent reference measurements",
                       "magnetometer_consistency": "diagnostic only",
                       "magnetometer_calibration": "blocked pending independent reference measurements",
                       "device_loop_timing": "conditionally usable for offline replay",
                       "pc_minus_mcu_relative_rate": "diagnostic only",
                       "imu_conversion_epoch": "blocked pending independent reference measurements",
                       "combined_rf_nuisance": "conditionally usable for offline replay",
                       "lo_offset_drift_and_satellite_carrier": "blocked pending independent reference measurements",
                       "sdr_sample_rate_and_delays": "blocked pending independent reference measurements",
                   })
    # Keep complete time histories, including covariance, for independent checks.
    with (args.output/"results.json").open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2, default=encode, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
