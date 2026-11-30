"""Replay the frozen Stage 9.7 Doppler fits and Stage 9.8 evidence."""
import csv
import json

import numpy as np

from . import fractional_frequency
from .imu import digest, rms


def replay(root):
    release = root / "docs/stage97_static_release"
    stage98 = root / "docs/stage98"
    fit_path = release / "blind_results.json"
    fits = json.loads(fit_path.read_text(encoding="utf-8"))
    integrity_path = stage98 / "IQ_integrity.json"
    integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
    comparison_path = stage98 / "correction_comparison.csv"
    with comparison_path.open(newline="") as stream:
        comparison = list(csv.DictReader(stream))
    output, series = {}, {}
    for session, models in fits.items():
        fit = models["primary"]
        path = release / session / "primary_residuals.csv"
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        t = np.array([float(row["nominal_relative_s"]) for row in rows])
        train = np.array([row["split"] == "train" for row in rows])
        observed = np.array([float(row["observed_offset_hz"]) for row in rows])
        predicted = np.array([float(row["prediction_hz"]) for row in rows])
        ids = list(fit["combined_intercepts_hz"])
        track_ids = np.array([row["internal_id"] for row in rows])
        tracks = (track_ids[:, None] == ids).astype(float)
        center = fit["clock_center_relative_s"]
        drift = fit["conditional_common_drift_hz_per_s"]
        offsets = np.array([fit["combined_intercepts_hz"][sid] for sid in ids])
        slopes = np.array([fit["combined_track_slopes_hz_per_s"][sid] for sid in ids])
        nuisance = tracks @ offsets + (t - center) * (tracks @ slopes)
        geometric = predicted - nuisance
        before = observed - geometric
        after = observed - predicted
        if not train.any() or not (~train).any() or not np.all(tracks.any(axis=1)):
            raise ValueError("Invalid archived split or track identity")
        if not np.allclose(after, [float(row["residual_hz"]) for row in rows], atol=.001, rtol=0):
            raise ValueError("Frozen RF residual mismatch")
        design = tracks
        if fit["model"] == "M1":
            design = np.column_stack((tracks, t - center))
        elif fit["model"] == "M2":
            design = np.hstack((tracks, tracks * (t - center)[:, None]))
        x = design[train]
        covariance = np.linalg.inv(x.T @ x) * (after[train] @ after[train]) / (len(x) - x.shape[1])
        # Use the documented tuner setting solely as the scale for reporting
        # fractions. This does not substitute for a satellite nominal carrier.
        fractional = fractional_frequency(offsets, 1625800000)
        output[session] = dict(
            source_capture_sha256=integrity[session]["sha256"], residual_source=str(path),
            residual_sha256=digest(path), frozen_fit_sha256=digest(fit_path),
            iq_audit_sha256=digest(integrity_path), comparison_sha256=digest(comparison_path),
            nominal_iq_duration_s=integrity[session]["nominal_duration_s"],
            model=fit["model"], model_selection="frozen training BIC",
            reference_epoch_nominal_sample_elapsed_s=center,
            absolute_reference_epoch_utc=None, track_ids=ids, combined_intercept_hz=offsets,
            combined_intercept_ppm_at_tuner=fractional * 1e6,
            combined_intercept_ppb_at_tuner=fractional * 1e9,
            conversion_reference_hz=1625800000, combined_slope_hz_per_s=slopes,
            common_slope_hz_per_s=drift, parameter_covariance_conditional=covariance,
            covariance_order="track intercepts in track_ids order, then common or per-track slopes",
            covariance_limits="Fixed fitted geometry and iid unit-weight residuals. Excludes orbit, epoch, extraction and shared-error uncertainty.",
            comparison={name: dict(count=int(mask.sum()), geometric_only_rms_hz=rms(before[mask]),
                                    with_nuisance_rms_hz=rms(after[mask]))
                        for name, mask in [("train", train), ("heldout", ~train)]},
            stage98_physical_correction_replay=[r for r in comparison if r["session"] == session],
            receiver_oscillator_estimate=None, satellite_frequency_estimate=None,
            validation="conditional chronological heldout under frozen identification and geometry",
            valid_for="same session and track hypotheses only")
        series[session] = (t, train, observed, geometric, before, after)
    return output, series


UNAVAILABLE = {
    "receiver_rf_oscillator": "Traceable RF references separating LO, sample scaling and transmitter effects",
    "sdr_sample_rate": "Independent sample-index/time anchors or simultaneous traceable RF tones",
    "receiver_processing_delay": "Common-clock input marker and separately timestamped processing/output event",
    "antenna_cable_delay": "Calibrated path or loopback comparison with resolved endpoints",
    "satellite_carrier_offset": "Independent receiver/reference calibration and established transmit carrier and geometry",
}

