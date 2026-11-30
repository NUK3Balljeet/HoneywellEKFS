"""Sensor-output and loop-timing analysis for the November V5 recordings."""
import csv
from datetime import datetime
import hashlib

import numpy as np

from . import subtract_bias, timing_intervals


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        values = np.loadtxt(stream, delimiter=",", usecols=range(1, len(header)), ndmin=2)
        stream.seek(0)
        next(reader)
        epoch = None
        host = []
        for row in reader:
            stamp = datetime.fromisoformat(row[0])
            if stamp.utcoffset() is None:
                raise ValueError("Host timestamp lacks UTC offset")
            if epoch is None:
                epoch = stamp
            host.append((stamp - epoch).total_seconds())
    if len(host) != len(values) or not np.isfinite(values).all():
        raise ValueError("Unaligned or nonfinite recording")
    return dict(zip(header[1:], values.T)), np.array(host), epoch.isoformat()


def quantiles(values):
    if len(values) == 0:
        return None
    return dict(zip(("min", "p01", "median", "p99", "max"),
                    np.percentile(values, [0, 1, 50, 99, 100])))


def timing(data, host):
    dt, steps, rolls = timing_intervals(data["t_us"], data["seq"])
    dh = np.diff(host)
    # The observed 8-second step is a host timebase event. Exclude its edge
    # and fit uninterrupted adjacent two-minute windows independently.
    host_edges = (dh < 0) | (np.abs(dh - dt) > 1)
    good = (dt > 0) & (steps > 0)
    elapsed = np.r_[0, np.cumsum(np.where(good, dt, 0))]
    slopes = []
    cuts = np.r_[0, np.flatnonzero(host_edges | ~good) + 1, len(host)]
    for begin, end in zip(cuts[:-1], cuts[1:]):
        bounds = np.searchsorted(elapsed, np.arange(elapsed[begin], elapsed[end - 1], 120))
        for lo, hi in zip(bounds[:-1], bounds[1:]):
            t = elapsed[lo:hi] - elapsed[lo]
            offset = host[lo:hi] - elapsed[lo:hi]
            slopes.append(np.polyfit(t, offset, 1)[0] * 1e6)
    normal = good & ~host_edges & (steps == 1)
    pause = good & (dt > .1)
    event_indices = np.flatnonzero(rolls | ~good | (steps != 1) | host_edges)
    return elapsed, dt, good & (steps == 1), {
        "device_interval_s": quantiles(dt[good]),
        "host_interval_s": quantiles(dh),
        "host_minus_device_interval_s_contiguous": quantiles((dh - dt)[normal]),
        "host_minus_device_interval_std_s": np.std((dh - dt)[normal], ddof=1) if normal.sum() > 1 else None,
        "effective_saved_row_rate_hz": np.sum(good) / np.sum(dt[good]) if good.any() else None,
        "host_minus_device_rate_ppm": quantiles(slopes) if slopes else None,
        "rate_window_count": len(slopes),
        "rate_uncertainty": "Window dispersion; includes host clock and latency variation",
        "long_intervals_over_100ms": int(pause.sum()),
        "long_after_status_phase": int((pause & (data["seq"][:-1] % 25 == 1)).sum()),
        "missing_sequence_numbers": int(np.maximum(steps - 1, 0).sum()),
        "clock_axis": "Diagnostic elapsed loop time. Breaks are flagged; clock reset intervals have unknown duration.",
        "rate_sign": "Positive means host elapsed accumulates faster than MCU elapsed",
        "validation": "Conditional relative rate on uninterrupted segments; no independent clock reference",
        "events": [dict(row_index=int(i+1), sequence=int(data["seq"][i+1]),
                        device_dt_s=dt[i], host_dt_s=dh[i], seq_delta=int(steps[i]),
                        plausible_wrap=bool(rolls[i]), host_discontinuity=bool(host_edges[i]))
                   for i in event_indices],
    }


def block_stats(values, blocks):
    mean = np.array([values[s].mean(axis=0) for s in blocks])
    sample_cov = np.atleast_2d(np.cov(np.concatenate([values[s] for s in blocks]), rowvar=False))
    block_cov = np.atleast_2d(np.cov(mean, rowvar=False))
    return dict(mean=mean.mean(axis=0), sample_covariance=sample_cov,
                sample_std=np.sqrt(np.diag(sample_cov)),
                block_mean_std=np.sqrt(np.diag(block_cov)),
                covariance_of_mean_conditional=block_cov / len(blocks),
                block_means=mean, blocks=len(blocks))


def adjacent_output_stability(values, blocks, dt):
    """One-step difference RMS / sqrt(2) at consecutive 40 ms loop reads."""
    indices = np.concatenate([np.arange(s.start, s.stop - 1) for s in blocks])
    indices = indices[np.abs(dt[indices] - .04) <= .0004]
    statistic = rms(values[indices + 1] - values[indices]) / np.sqrt(2) if len(indices) else None
    return dict(nominal_interval_s=.04, pair_count=len(indices), difference_rms_over_sqrt2=statistic)


def rms(samples):
    return np.sqrt(np.mean(np.square(samples), axis=0))


def analyze(path):
    d, host, epoch = load(path)
    t, dt, continuous, clock = timing(d, host)
    xyz = lambda prefix: np.column_stack([d[prefix + a] for a in "xyz"])
    acc, gyro, mag = xyz("a"), np.deg2rad(xyz("g")), xyz("m")
    gravity = xyz("grav")
    angles = np.column_stack([d[a + "_deg"] for a in ("roll", "pitch", "heading")])
    health = (d["sys_error"] == 0) & (d["self_test"] == 15) & (d["sys_status"] == 5)
    states = ("cal_sys", "cal_gyro", "cal_accel", "cal_mag")
    cuts = np.searchsorted(t, np.arange(0, t[-1], 60))
    blocks, audit = [], []
    for lo, hi in zip(cuts[:-1], cuts[1:]):
        s = slice(lo, hi)
        reasons = []
        if t[lo] < 300:
            reasons.append("first five minutes reserved for handling and settling")
        if not health[s].all() or not continuous[lo:hi-1].all():
            reasons.append("health or timestamp/sequence discontinuity")
        if np.any(np.ptp(np.rad2deg(np.unwrap(np.deg2rad(angles[s]), axis=0)), axis=0) > 1):
            reasons.append("fused orientation range >1 degree")
        if np.max(np.abs(np.rad2deg(gyro[s]))) > 1:
            reasons.append("gyro excursion >1 deg/s")
        if np.max(np.linalg.norm(acc[s] - np.median(acc[s], axis=0), axis=1)) > .20:
            reasons.append("acceleration excursion >0.20 m/s²")
        row = dict(first_row=int(lo), last_row=int(hi-1), elapsed_first_s=t[lo],
                   elapsed_last_s=t[hi-1], first_seq=int(d["seq"][lo]), last_seq=int(d["seq"][hi-1]),
                   cal_states={k: np.unique(d[k][s]).tolist() for k in states},
                   temperature_proxy_range_c=[d["temperature_c"][s].min(), d["temperature_c"][s].max()],
                   reasons=reasons, usage="excluded")
        audit.append(row)
        if not reasons:
            blocks.append((s, row))
    # First accepted pose defines the estimation domain. A new pose can test
    # apparent gyro zero but cannot validate an acceleration projection.
    if len(blocks) < 8:
        raise ValueError("Insufficient quiet blocks")
    reference = np.mean(acc[blocks[0][0]], axis=0)
    same_pose = [(s, r) for s, r in blocks if np.linalg.norm(acc[s].mean(0) - reference) < .12]
    split = 2 * len(same_pose) // 3
    if split < 4 or len(same_pose) - split < 2:
        raise ValueError("Insufficient same-pose training or holdout blocks")
    train = [s for s, _ in same_pose[:split]]
    hold = [s for s, _ in same_pose[split:]]
    for i, (_, row) in enumerate(same_pose):
        row["usage"] = "training" if i < split else "same_pose_holdout"
    alternate = []
    for s, row in blocks:
        if row["usage"] == "excluded":
            row["usage"] = "different_pose_diagnostic"
            alternate.append(s)
    g = block_stats(gyro, train)
    direction = reference / np.linalg.norm(reference)
    # Norm residual relative to standard gravity: a scalar diagnostic.
    # Fused gravity direction is evaluated separately, since it shares the IMU.
    magnitude = np.linalg.norm(acc, axis=1)
    norm_error = magnitude - 9.80665
    residual = norm_error[:, None]
    a = block_stats(residual, train)
    hold_idx = np.concatenate([np.arange(s.start, s.stop) for s in hold])
    train_idx = np.concatenate([np.arange(s.start, s.stop) for s in train])
    alt_idx = np.concatenate([np.arange(s.start, s.stop) for s in alternate]) if alternate else None
    g.update(units="rad/s", reference="apparent zero angular rate; Earth rotation unresolved",
             short_term=adjacent_output_stability(gyro, train, dt),
             holdout_raw_rms=rms(gyro[hold_idx]), holdout_corrected_rms=rms(subtract_bias(gyro[hold_idx], g["mean"])),
             holdout_raw_mean=gyro[hold_idx].mean(0),
             holdout_corrected_mean=(subtract_bias(gyro[hold_idx], g["mean"])).mean(0),
             different_pose_raw_mean=None if alt_idx is None else gyro[alt_idx].mean(0),
             different_pose_corrected_mean=None if alt_idx is None else (gyro[alt_idx] - g["mean"]).mean(0))
    a.update(units="m/s^2", reference_gravity_mps2=9.80665, reference_direction=direction,
             holdout_raw_rms=rms(residual[hold_idx]),
             holdout_corrected_rms=rms(residual[hold_idx] - a["mean"]),
             fused_gravity_mean_mps2=gravity[train_idx].mean(0),
             accel_minus_fused_gravity_mean_mps2=(acc[train_idx] - gravity[train_idx]).mean(0),
             different_pose_norm_offset_mps2=None if alt_idx is None else norm_error[alt_idx].mean(),
             full_axis_output=block_stats(acc, train),
             short_term=adjacent_output_stability(acc, train, dt))
    result = dict(path=str(path), sha256=digest(path), reference_epoch_host_received=epoch,
                  first_training_loop_elapsed_s=t[train[0].start], rows=len(t), window_audit=audit,
                  unassigned_tail_rows=len(t) - cuts[-1],
                  timing=clock, gyro=g, acceleration=a,
                  magnetometer=dict(units="uT", output=block_stats(mag, train),
                                    holdout_mean=mag[hold_idx].mean(0),
                                    different_pose_mean=None if alt_idx is None else mag[alt_idx].mean(0),
                                    cal_counts={k: np.unique(d[k], return_counts=True) for k in states}),
                  validation="conditional within recording; independent rest/pose absent",
                  valid_for="observed BNO055 configuration and accepted quiet intervals only",
                  covariance_limits="60-second mean dispersion divided by block count assumes independent blocks; excludes systematic error and transfer")
    return result, dict(t=t, dt=dt, host=host, gyro=gyro, accel=acc, mag=mag, norm=residual,
                        train= train_idx, heldout=hold_idx, cal_mag=d["cal_mag"])

