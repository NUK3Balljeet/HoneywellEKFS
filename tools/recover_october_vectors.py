"""Recover plotted data from the original 43931 vector PDF, not original RF tables.

The source SHA-256 and tick positions pin this extraction to a reviewed figure.
All derived values retain figure provenance and are forbidden for EKF admission.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import numpy as np
from pypdf import PdfReader
from pypdf.generic import ContentStream

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from honeywell_nav.recorded_iridium import read_zip_log

ARCHIVE = "Honeywell 2026 Fall -20261115T004107Z-1-003.zip"
MEMBER = "Honeywell 2026 Fall /Notes_NTGN/Iridium_Decode_Figures/5Min/doppler_vs_tle_sat_norad_43931.pdf"
SOURCE_HASH = "be7f0e0c054e3b6b024ac9f112f1b53861be8e7b9546f0983805847e8be5fbfa"
ORANGE = np.array([.90196079, .61960786, 0])


def affine(values):
    a, b, c, d, e, f = map(float, values)
    return np.array([[a, c, e], [b, d, f], [0, 0, 1.]])


def drawing_paths(operations):
    """Resolve q/Q/cm graphics transforms; retain painted paths and source ops."""
    matrix = np.eye(3)
    stroke = fill = (0., 0., 0.)
    stack, paths, current = [], [], []
    def point(values):
        return (matrix @ [float(values[0]), float(values[1]), 1])[:2].tolist()
    for i, (args, op) in enumerate(operations):
        if op == b"q":
            stack.append((matrix.copy(), stroke, fill))
        elif op == b"Q":
            matrix, stroke, fill = stack.pop()
        elif op == b"cm":
            matrix = matrix @ affine(args)
        elif op in (b"SCN", b"RG") and len(args) == 3:
            stroke = tuple(map(float, args))
        elif op in (b"scn", b"rg") and len(args) == 3:
            fill = tuple(map(float, args))
        elif op in (b"m", b"l"):
            current.append((op.decode(), point(args), i))
        elif op == b"c":
            current.append(("c", [point(args[j:j+2]) for j in (0, 2, 4)], i))
        elif op == b"h":
            current.append(("h", [], i))
        elif op in (b"S", b"s", b"f", b"f*", b"B", b"B*", b"b", b"b*", b"n"):
            if current and op != b"n":
                paths.append(dict(commands=current, stroke=stroke, fill=fill, paint=op.decode(), end_op=i))
            current = []
    if stack:
        raise ValueError("Unbalanced PDF graphics stack")
    return paths


def linear_map(values, source0, source1, target0, target1):
    if source0 == source1:
        raise ValueError("Degenerate tick calibration")
    return target0 + (np.asarray(values) - source0) * (target1-target0)/(source1-source0)


def extract(data):
    if hashlib.sha256(data).hexdigest() != SOURCE_HASH:
        raise ValueError("Unreviewed PDF: source digest mismatch")
    reader = PdfReader(BytesIO(data))
    page = reader.pages[0]
    paths = drawing_paths(ContentStream(page.get_contents(), reader).operations)
    # Reviewed tick strokes in the original content coordinate system. Convert
    # through the actual PDF's page and local transforms; not image pixels.
    matrix = affine([.75, 0, 0, -.75, 0, 656]) @ affine([1, 0, 0, 1, -88.6666564, -57.25])
    def transform(x, y):
        return (matrix @ [x, y, 1])[:2]
    x0 = transform(133, 0)[0]
    x300 = .75 * 1851.33334
    y_zero = transform(133, 389.829162)[1]
    y_5000 = transform(133, 344.940002)[1]
    y_res_zero = transform(133, 725.222229)[1]
    y_res_five = transform(133, 683.77777)[1]
    markers, polylines = {}, []
    for path in paths:
        commands = path["commands"]
        vertices = np.array([args for op, args, _ in commands if op in ("m", "l")])
        if len(vertices) > 3 and not any(op == "c" for op, _, _ in commands) and np.allclose(path["stroke"], ORANGE):
            polylines.append((vertices, commands[0][2], path["end_op"]))
        if sum(op == "c" for op, _, _ in commands) == 4 and np.allclose(path["stroke"], [0, 0, 0]) and path["paint"] == "S":
            coords = [args for op, args, _ in commands if op in ("m", "l")]
            coords += [xy for op, args, _ in commands if op == "c" for xy in args]
            coords = np.array(coords)
            center = (coords.min(axis=0) + coords.max(axis=0))/2
            freq = float(linear_map(center[1], y_zero, y_5000, 0, 5000))
            if x0 <= center[0] <= x300 and -5000 <= freq <= 35000:
                markers[tuple(np.round(center, 4))] = (center, commands[0][2])
    measured = sorted(markers.values(), key=lambda p: p[0][0])
    residual_candidates = [p for p in polylines if len(p[0]) == 48 and p[0][:, 1].max() < 350]
    theory_candidates = [p for p in polylines if len(p[0]) > 100 and p[0][:, 1].min() > 350]
    if len(residual_candidates) != 1 or len(theory_candidates) != 1:
        raise ValueError(f"Unexpected figure layout: {len(measured)} markers, {len(residual_candidates)} residuals, {len(theory_candidates)} curves")
    residual, residual_start, residual_end = residual_candidates[0]
    theory, theory_start, theory_end = theory_candidates[0]
    # The black legend symbol also lies inside the plot box. Match observation
    # markers to independently drawn lower-panel residual abscissae instead.
    measured = [p for p in measured if np.min(np.abs(residual[:, 0]-p[0][0])) < 2e-5]
    if len(measured) != 48:
        raise ValueError("Expected 48 upper markers matched to residual abscissae")
    positions = np.array([p[0] for p in measured])
    if not np.allclose(positions[:, 0], residual[:, 0], atol=2e-5, rtol=0):
        raise ValueError("Upper observations and residual x coordinates disagree")
    time = linear_map(positions[:, 0], x0, x300, 0, 300)
    measured_hz = linear_map(positions[:, 1], y_zero, y_5000, 0, 5000)
    residual_hz = linear_map(residual[:, 1], y_res_zero, y_res_five, 0, 5)
    theory_t = linear_map(theory[:, 0], x0, x300, 0, 300)
    theory_hz = linear_map(theory[:, 1], y_zero, y_5000, 0, 5000)
    # A new cubic interpolation of the plotted curve, never orbital propagation.
    from scipy.interpolate import CubicSpline
    independent_residual = measured_hz - CubicSpline(theory_t, theory_hz)(time)
    rows = []
    for i in range(48):
        rows.append(dict(index=i, figure_time_s=float(time[i]), figure_measured_relative_ringalert_hz=float(measured_hz[i]),
                         figure_residual_hz=float(residual_hz[i]),
                         figure_implied_fitted_prediction_hz=float(measured_hz[i]-residual_hz[i]),
                         interpolated_plot_residual_hz=float(independent_residual[i]),
                         marker_content_operation=measured[i][1],
                         navigation_admissible=False, source_kind="vector_figure_approximation"))
    summary = dict(schema="honeywell.october-vector-recovery/1", source_archive=ARCHIVE,
        source_member=MEMBER, source_sha256=SOURCE_HASH, observations=48,
        figure_residual_rms_hz=float(np.sqrt(np.mean(residual_hz**2))),
        independently_interpolated_plot_rms_hz=float(np.sqrt(np.mean(independent_residual**2))),
        residual_reconstruction_max_difference_hz=float(np.max(np.abs(independent_residual-residual_hz))),
        time_range_s=[float(time.min()), float(time.max())],
        frequency_range_hz=[float(measured_hz.min()), float(measured_hz.max())],
        content_operations=dict(residual=[residual_start, residual_end], prediction=[theory_start, theory_end]),
        tick_calibration_page_points=dict(x_0=x0, x_300=x300, upper_zero=y_zero, upper_5000=y_5000,
            residual_zero=y_res_zero, residual_five=y_res_five),
        warning="Approximate plotted coordinates, NOT original measurement table, TLE propagation, verified identity, covariance or exact fit reproduction",
        reported_frequency_offset_hz=-7, reported_lag_s=-.1, fit_objective=None, fit_mask=None, lag_convention=None,
        ekf_admitted_observations=0)
    return rows, np.column_stack([theory_t, theory_hz]), summary


def compare_log(rows):
    records = list(read_zip_log(ROOT / "Honeywell 2026 Fall -20261115T004107Z-1-001.zip", "Honeywell 2026 Fall /gr_iridium/5min.parsed"))
    numeric = [r for r in records if r.relative_time_s is not None and r.estimated_burst_frequency_hz is not None]
    matches = []
    for row in rows:
        nearest = min(numeric, key=lambda r: abs(r.relative_time_s-row["figure_time_s"]))
        matches.append(dict(figure_index=row["index"], log_line=nearest.line_number,
            figure_time_s=row["figure_time_s"], log_time_s=nearest.relative_time_s,
            log_minus_figure_time_s=nearest.relative_time_s-row["figure_time_s"],
            message_type=nearest.message_type, internal_satellite_id=nearest.internal_satellite_id,
            logged_rf_hz=nearest.estimated_burst_frequency_hz,
            implied_carrier_hypothesis_hz=nearest.estimated_burst_frequency_hz-row["figure_measured_relative_ringalert_hz"],
            verified_same_burst=False))
    return matches


def joint_log_candidates(rows):
    """Exploratory joint match; explicit thresholds are not a fit-selection mask."""
    records = list(read_zip_log(ROOT / "Honeywell 2026 Fall -20261115T004107Z-1-001.zip", "Honeywell 2026 Fall /gr_iridium/5min.parsed"))
    matches = []
    for row in rows:
        candidates = [r for r in records if r.relative_time_s is not None and r.estimated_burst_frequency_hz is not None
            and abs(r.relative_time_s-row["figure_time_s"]) < .005
            and abs(r.estimated_burst_frequency_hz-(1_626_270_833.3333333+row["figure_measured_relative_ringalert_hz"])) < 1000]
        if candidates:
            r = min(candidates, key=lambda r: abs(r.relative_time_s-row["figure_time_s"]))
            matches.append(dict(figure_index=row["index"], log_line=r.line_number,
                log_minus_figure_time_s=r.relative_time_s-row["figure_time_s"],
                log_minus_figure_rf_hypothesis_hz=r.estimated_burst_frequency_hz-(1_626_270_833.3333333+row["figure_measured_relative_ringalert_hz"]),
                message_type=r.message_type, internal_satellite_id=r.internal_satellite_id,
                verified_same_burst=False))
    return matches


def extract_measurement_table(data):
    """Recover the separate figure's filled IRIDIUM167 triangle coordinates."""
    expected = "893cbde2e4c22f9fd7850e7aa2ff875950c099901e9e38f838107522d8e440c8"
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unreviewed measurement-table figure")
    reader = PdfReader(BytesIO(data))
    paths = drawing_paths(ContentStream(reader.pages[0].get_contents(), reader).operations)
    points = []
    for path in paths:
        commands = path["commands"]
        if path["paint"] == "f*" and tuple(c[0] for c in commands) == ("m", "l", "l", "l", "h") and np.allclose(path["fill"], [0, .450980395, .701960802]):
            # Triangle center is the centroid of its first three vertices.
            center = np.mean([commands[i][1] for i in range(3)], axis=0)
            if 36 <= center[0] <= 1138.5:  # exclude the external legend
                points.append(dict(figure_time_s=float(linear_map(center[0], 173.8125, 1000.6875, 0, 300)),
                    figure_measured_relative_ringalert_hz=float(linear_map(center[1], 302.687516, 370.687508, 0, 10000)),
                    content_operation=commands[0][2], assigned_label="IRIDIUM167 decoded (analyst figure label)"))
    if len(points) != 48:
        raise ValueError("Expected 48 decoded IRIDIUM167 symbols in measurement-table figure")
    return sorted(points, key=lambda p: p["figure_time_s"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/october_doppler_recovery/vector_v3")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with ZipFile(ROOT / ARCHIVE) as archive:
        rows, curve, summary = extract(archive.read(MEMBER))
    with ZipFile(ROOT / "Honeywell 2026 Fall -20261115T004107Z-1-001.zip") as archive:
        classified = extract_measurement_table(archive.read("Honeywell 2026 Fall /Notes_NTGN/Iridium_Decode_Figures/5Min/measurement_table.pdf"))
    summary["classification_figure_match"] = dict(count=48,
        max_time_difference_s=max(abs(a["figure_time_s"]-b["figure_time_s"]) for a, b in zip(rows, classified)),
        max_frequency_difference_hz=max(abs(a["figure_measured_relative_ringalert_hz"]-b["figure_measured_relative_ringalert_hz"]) for a, b in zip(rows, classified)),
        conclusion="Same 48 points as the filled IRIDIUM167-decoded class; original decoder quality mask still absent")
    joint = joint_log_candidates(rows)
    summary["joint_log_candidate_count"] = len(joint)
    import csv
    for filename, records in [("figure_48_approximate.csv", rows), ("nearest_log_candidates.csv", compare_log(rows)),
                              ("joint_log_candidates.csv", joint), ("measurement_table_decoded_167_approximate.csv", classified)]:
        with (args.output / filename).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=records[0].keys())
            writer.writeheader()
            writer.writerows(records)
    np.savetxt(args.output / "plotted_fitted_prediction_curve.csv", curve, delimiter=",", header="figure_time_s,figure_prediction_hz", comments="")
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True, constrained_layout=True)
    axes[0].plot(curve[:, 0], curve[:, 1]/1000, color="#c58a00", label="Fitted prediction curve recovered from PDF")
    axes[0].scatter([r["figure_time_s"] for r in rows], [r["figure_measured_relative_ringalert_hz"]/1000 for r in rows], s=16, color="black", label="48 plotted observations (approximate)")
    axes[0].set(ylabel="Relative to unnamed ring-alert carrier [kHz]", title="NORAD 43931 historical figure reconstruction; no new TLE prediction")
    axes[1].plot([r["figure_time_s"] for r in rows], [r["figure_residual_hz"] for r in rows], ".-", lw=.6, label=f"PDF residual series; RMS {summary['figure_residual_rms_hz']:.3f} Hz")
    axes[1].scatter([r["figure_time_s"] for r in rows], [r["interpolated_plot_residual_hz"] for r in rows], marker="x", label="Measured minus interpolated PDF curve", s=20)
    axes[1].axhline(0, lw=.6, color="gray")
    axes[1].set(xlabel="Figure-relative time [s]; UTC unresolved", ylabel="Residual [Hz]")
    for ax in axes:
        ax.grid(alpha=.2)
        ax.legend(fontsize=8)
    fig.savefig(args.output / "historical_43931_vector_reconstruction.png", dpi=160)
    plt.close(fig)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
