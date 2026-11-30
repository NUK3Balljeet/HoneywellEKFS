"""Post-extraction evidence/figure comparison. Never feeds references to detector.

Run only after extraction output is frozen. Produces no EKF measurements and no
satellite prediction in the absence of certified UTC, NORAD and historical TLE.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def readiness_reasons(row, duplicate=False):
    # This schema is an RF evidence record, not a certified navigation adapter.
    # Filling missing fields with strings cannot bypass the production contract.
    reasons = ["not_certified_navigation_dataset"]
    if not row.get("valid_carrier_estimate"):
        reasons.append("frequency_consistency_failed")
    if not row.get("decoded", {}).get("protocol_identity_validated"):
        reasons.append("protocol_identity_not_validated")
    if not row.get("decoded", {}).get("protocol_identity_validated") or len(row.get("channel_candidates", [])) != 1:
        reasons.append("nominal_channel_not_independently_supported")
    for field, reason in [("norad_id", "missing_verified_NORAD"), ("utc", "missing_verified_UTC"),
                          ("frequency_sigma_hz", "missing_calibrated_frequency_uncertainty"),
                          ("orbital_provenance", "missing_historical_orbital_provenance"),
                          ("full_covariance_evidence", "missing_shared_clock_covariance"),
                          ("transmitter_frequency_prior", "missing_transmitter_nuisance_prior")]:
        if row.get(field) is None:
            reasons.append(reason)
    sigma = row.get("frequency_sigma_hz")
    if sigma is not None and (not isinstance(sigma, (float, int)) or not np.isfinite(sigma) or sigma <= 0):
        reasons.append("invalid_frequency_uncertainty")
    if "phase_fit" in row and abs(row["phase_fit"]["frequency_hz"]-row["autocorrelation_tone_hz"]) >= 50:
        reasons.append("autocorrelation_crosscheck_failed")
    if duplicate:
        reasons.append("duplicate_RF_integration")
    return reasons


def local_minute_hypothesis():
    local = datetime(2026, 10, 30, 18, 59, tzinfo=ZoneInfo("America/Chicago"))
    return local.astimezone(timezone.utc)


def postprocess(run, output):
    run, output = Path(run), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    raw = (run/"observations.jsonl").read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    summary = json.loads((run/"summary.json").read_text())
    if summary["detector_uses_figures_or_logs"]:
        raise ValueError("Independent detector contract violated")
    unique, duplicates = [], {}
    for row in rows:
        if not row.get("decoded", {}).get("protocol_identity_validated"):
            continue
        previous = next((p for p in unique if abs(p["frame_uw_start_complex_sample"]-row["frame_uw_start_complex_sample"]) <= 96
            and abs(p["received_rf_hypothesis_hz"]-row["received_rf_hypothesis_hz"]) < 1000), None)
        if previous:
            duplicates[row["observation_id"]] = previous["observation_id"]
        else:
            unique.append(row)
    statuses = []
    for row in rows:
        reasons = readiness_reasons(row, row["observation_id"] in duplicates)
        statuses.append(dict(observation_id=row["observation_id"], navigation_admissible=not reasons,
                             reasons=reasons, duplicate_of=duplicates.get(row["observation_id"])))
    (output/"admission_status.json").write_text(json.dumps(statuses, indent=2))
    reference_path = ROOT/"docs/october_doppler_recovery/vector_v3/figure_48_approximate.csv"
    reference = list(csv.DictReader(reference_path.open()))
    matches, used = [], set()
    # All settings below belong ONLY to comparison, never extraction/admission.
    for ref in reference:
        t, f = float(ref["figure_time_s"]), float(ref["figure_measured_relative_ringalert_hz"])
        candidates = [r for r in rows if r.get("valid_carrier_estimate") and r["observation_id"] not in used
            and abs(r["relative_time_hypothesis_s"]-t) < .010
            and abs(r["received_rf_hypothesis_hz"]-(1_626_270_833.3333333+f)) < 1000]
        if not candidates:
            continue
        row = min(candidates, key=lambda r: abs(r["relative_time_hypothesis_s"]-t))
        used.add(row["observation_id"])
        matches.append(dict(figure_index=int(ref["index"]), observation_id=row["observation_id"],
            figure_time_s=t, independent_integration_time_s=row["relative_time_hypothesis_s"],
            integration_minus_figure_time_s=row["relative_time_hypothesis_s"]-t,
            independent_minus_figure_frequency_hz=row["received_rf_hypothesis_hz"]-(1_626_270_833.3333333+f),
            independently_validated_internal_id=row.get("decoded",{}).get("internal_satellite_id")
                if row.get("decoded",{}).get("protocol_identity_validated") else None))
    with (output/"figure_comparison.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(matches[0]) if matches else ["figure_index"])
        writer.writeheader()
        writer.writerows(matches)
    compact = []
    for row in rows:
        if "received_rf_hypothesis_hz" not in row:
            continue
        compact.append(dict(observation_id=row["observation_id"],
            prefix_start_complex_sample=row["prefix_start_complex_sample"], prefix_end_complex_sample=row["prefix_end_complex_sample"],
            integration_epoch_complex_sample=row["integration_epoch_complex_sample"], relative_time_hypothesis_s=row["relative_time_hypothesis_s"],
            received_rf_hypothesis_hz=row["received_rf_hypothesis_hz"],
            conditional_phase_sigma_hz=row["phase_fit"]["conditional_sigma_hz"], total_frequency_sigma_hz=None,
            valid_frequency_consistency=row["valid_carrier_estimate"],
            autocorrelation_crosscheck_pass=abs(row["phase_fit"]["frequency_hz"]-row["autocorrelation_tone_hz"]) < 50,
            internal_satellite_id=row.get("decoded",{}).get("internal_satellite_id"),
            protocol_identity_validated=row.get("decoded",{}).get("protocol_identity_validated",False),
            channel_candidates=row["channel_candidates"], norad_id=None, utc=None, navigation_admissible=False))
    with (output/"frequency_observations.jsonl").open("w") as stream:
        for row in compact:
            stream.write(json.dumps(row)+"\n")
    good = [r for r in rows if r.get("valid_carrier_estimate")]
    rf_ready = [r for r in unique if r.get("valid_carrier_estimate") and len(r["channel_candidates"]) == 1]
    cross_checked = [r for r in rf_ready if abs(r["phase_fit"]["frequency_hz"]-r["autocorrelation_tone_hz"]) < 50]
    estimator_diagnostics = {}
    for label, values in {
        "prefix_duration_ms":[1000*r["prefix_duration_hypothesis_s"] for r in rf_ready],
        "conditional_phase_sigma_hz":[r["phase_fit"]["conditional_sigma_hz"] for r in rf_ready],
        "phase_vs_ML_hz":[abs(r["phase_fit"]["frequency_hz"]-r["maximum_likelihood_tone_hz"]) for r in rf_ready],
        "phase_vs_autocorrelation_hz":[abs(r["phase_fit"]["frequency_hz"]-r["autocorrelation_tone_hz"]) for r in rf_ready],
        "trimmed_window_max_change_hz":[max(abs(v-r["phase_fit"]["frequency_hz"]) for v in r["alternative_trimmed_estimates_hz"]) for r in rf_ready],
    }.items():
        estimator_diagnostics[label] = dict(zip(["minimum","median","p95","maximum"],np.quantile(values,[0,.5,.95,1]).tolist())) if values else None
    report = dict(schema="honeywell.independent-iridium-assessment/1", input_observations_sha256=hashlib.sha256(raw).hexdigest(),
        independent_extraction_script_sha256=summary["extraction_script_sha256"], reference_used_only_after_extraction=True,
        reference_sha256=hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        extracted_candidates=len(rows), consistent_frequency_estimates=len(good),
        validated_unique_protocol_packets=len(unique), duplicate_protocol_packets=len(duplicates),
        consistent_protocol_carrier_candidates=len(rf_ready),
        all_estimator_crosschecked_protocol_candidates=len(cross_checked),
        all_estimator_crosschecked_id_counts=dict(Counter(str(r["decoded"]["internal_satellite_id"]) for r in cross_checked)),
        estimator_diagnostics_for_primary_screened_protocol_candidates=estimator_diagnostics,
        consistent_protocol_id_counts=dict(Counter(str(r["decoded"]["internal_satellite_id"]) for r in rf_ready)),
        matched_figure_points=len(matches),
        figure_difference_rms_hz=float(np.sqrt(np.mean([r["independent_minus_figure_frequency_hz"]**2 for r in matches]))) if matches else None,
        comparison_mean_time_offset_s=float(np.mean([r["integration_minus_figure_time_s"] for r in matches])) if matches else None,
        blocker_counts=dict(Counter(reason for s in statuses for reason in s["reasons"])),
        admitted_observations=sum(s["navigation_admissible"] for s in statuses),
        satellite_predictions=0, fitted_frequency_correction_hz=None, fitted_lag_s=None,
        training_orbit_residual_rms_hz=None, withheld_orbit_residual_rms_hz=None)
    (output/"summary.json").write_text(json.dumps(report, indent=2))
    anchor = local_minute_hypothesis()
    timing = dict(schema="honeywell.iridium-timing-hypotheses/1", documented_local_start="2026-10-30 18:59 America/Chicago (timezone inferred)",
        local_utc_offset_s=-18000, minute_start_utc_hypothesis=anchor.isoformat(),
        if_note_truncates_to_minute_anchor_interval=[anchor.isoformat(),(anchor+timedelta(minutes=1)).isoformat()],
        if_note_rounds_to_nearest_minute_anchor_interval=[(anchor-timedelta(seconds=30)).isoformat(),(anchor+timedelta(seconds=30)).isoformat()],
        intervals_are_conditional=True, total_anchor_uncertainty_s=None, sample_clock_uncertainty_ppm=None,
        sample_time_resolution_s=1/2_400_000, integration_epoch_selection_resolution_s=.0001,
        relative_time_error_s_at_300s_for_assumed_ppm={str(ppm):300*ppm*1e-6 for ppm in [1,10,100]},
        independently_decoded_absolute_time_packets=0,
        warning="No timing fit or authenticated UTC anchor; conditional intervals do not bound note/PC-clock/sample-loss errors")
    (output/"timing.json").write_text(json.dumps(timing, indent=2))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(11,5), constrained_layout=True)
    ax.scatter([r["relative_time_hypothesis_s"] for r in good], [r["received_rf_hypothesis_hz"]/1e6 for r in good], s=8, color="gray", label="Consistent tone estimates; identities unresolved")
    for identifier in [67,71]:
        group = [r for r in rf_ready if r["decoded"]["internal_satellite_id"] == identifier]
        ax.scatter([r["relative_time_hypothesis_s"] for r in group], [r["received_rf_hypothesis_hz"]/1e6 for r in group], s=28, label=f"BCH/parity-validated protocol ID {identifier}")
    ax.set(xlabel="Integration epoch from sample zero [s, documented-rate hypothesis]", ylabel="Estimated received RF [MHz]",
           title="Independent extraction from original IQ; no assigned NORAD or UTC")
    ax.ticklabel_format(axis="y",useOffset=False)
    ax.grid(alpha=.2)
    ax.legend(fontsize=8)
    fig.savefig(output/"independent_received_frequency.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(11,4), constrained_layout=True)
    ax.scatter([r["figure_time_s"] for r in matches], [r["independent_minus_figure_frequency_hz"] for r in matches], s=20)
    ax.axhline(0, color="gray", lw=.7)
    ax.set(xlabel="Historical figure time [s]", ylabel="Independent minus figure-derived frequency [Hz]",
           title="Post-extraction reference comparison; no fitted frequency or time correction")
    ax.grid(alpha=.2)
    fig.savefig(output/"independent_vs_historical_figure.png", dpi=160)
    plt.close(fig)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=ROOT/"docs/independent_iridium/run_v2")
    parser.add_argument("--output", type=Path, default=ROOT/"docs/independent_iridium/assessment_v3")
    args = parser.parse_args()
    postprocess(args.run, args.output)
