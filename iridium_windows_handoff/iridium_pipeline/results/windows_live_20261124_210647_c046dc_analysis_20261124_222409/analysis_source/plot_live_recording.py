"""Render C++ diagnostic CSVs. All science/statistics/replays remain in C++."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter

parser = argparse.ArgumentParser()
parser.add_argument("analysis", type=Path)
parser.add_argument("--recording", type=Path)
args = parser.parse_args()
root = args.analysis
plots = root / "plots"
plots.mkdir(exist_ok=False)

def rows(name):
    with (root / name).open(newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))

def values(data, key):
    return [float(row[key]) for row in data]

metrics = {row["metric"]: float(row["value"]) for row in rows("metrics.csv")}
extra = {row["metric"]: float(row["value"]) for row in rows("diagnostic_metrics.csv")}
trace = rows("position_trace.csv")
measurements = rows("measurement_diagnostics.csv")
trials = rows("diagnostic_trials.csv")
trajectories = rows("diagnostic_trajectories.csv")
satellites = rows("satellite_summary.csv")
timeline = rows("callback_timeline.csv")
anchors = rows("ira_timing_diagnostics.csv")
sweep = rows("timing_hypothesis_sweep.csv")
plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .22, "figure.facecolor": "white"})
subtitle = (f"Recorded Windows run: {metrics['saved_duration']:.1f} s / {metrics['requested_duration']:.0f} s requested; "
            f"{metrics['recorded_accepted']:.0f} accepted, {metrics['recorded_rejected']:.0f} rejected; reference is evaluation only")
note = "Exact-height/orbit/UTC/TX assumptions are experimental. Host UTC is unverified."

fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True, constrained_layout=True)
for ax, key, refkey, seedkey, label in [
    (axes[0], "latitude_deg", "reference_latitude_deg", "initial_latitude_deg", "Latitude (degrees N)"),
    (axes[1], "longitude_deg", "reference_longitude_deg", "initial_longitude_deg", "Longitude (degrees; west is negative)"),
]:
    ax.plot(values(trace[1:], "time_s"), values(trace[1:], key), color="#2459a7", lw=1.6, label="Recorded EKF estimate")
    ax.scatter(0, metrics[seedkey], color="#777777", marker="s", s=25)
    ax.axhline(metrics[refkey], color="#22804b", ls="--", lw=1.5, label="Your supplied antenna reference")
    ax.axhline(metrics[seedkey], color="#777777", ls=":", lw=1.1, label="Initial guess")
    ax.scatter(float(trace[-1]["time_s"]), float(trace[-1][key]), color="#2459a7", s=28)
    ax.set_ylabel(label)
    formatter = ScalarFormatter(useOffset=False)
    formatter.set_scientific(False)
    ax.yaxis.set_major_formatter(formatter)
    ax.legend(loc="best", fontsize=9)
axes[0].set_title("Recorded latitude and longitude; initial guess is not a position fix\n" + subtitle)
axes[1].set_xlim(0, metrics["saved_duration"])
axes[1].set_xlabel("Reception time since first recorded sample (s)")
fig.savefig(plots / "01_latitude_longitude.png", dpi=180)
plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(13, 6), constrained_layout=True)
axes[0].plot(values(trace, "east_error_m"), values(trace, "north_error_m"), color="#2459a7", lw=1)
scatter = axes[0].scatter(values(trace, "east_error_m"), values(trace, "north_error_m"), c=values(trace, "time_s"), s=10, cmap="viridis")
axes[0].scatter(0, 0, marker="*", s=180, color="#22804b", label="Supplied reference", zorder=5)
axes[0].scatter(float(trace[0]["east_error_m"]), float(trace[0]["north_error_m"]), marker="s", s=55, color="black", label="Initial guess", zorder=5)
axes[0].scatter(float(trace[-1]["east_error_m"]), float(trace[-1]["north_error_m"]), marker="X", s=70, color="#c94032", label="Final estimate", zorder=5)
axes[0].set(xlabel="East of reference (m)", ylabel="North of reference (m)", title="Recorded trajectory in the local tangent plane")
axes[0].axis("equal")
axes[0].legend(fontsize=9)
fig.colorbar(scatter, ax=axes[0], label="Reception time (s)", shrink=.8)
axes[1].plot(values(trace, "time_s"), values(trace, "horizontal_error_m"), color="#2459a7", lw=1.5)
axes[1].axhline(float(trace[0]["horizontal_error_m"]), color="#777777", ls=":", label="Initial error")
for sat in satellites:
    axes[1].axvline(float(sat["first_time_s"]), ls="--", lw=.8, label=f"First accepted NORAD {sat['norad_id']}")
axes[1].set(xlabel="Reception time (s)", ylabel="Horizontal error against supplied reference (m)", title="Movement is not position recovery")
axes[1].legend(fontsize=9)
fig.suptitle(note, fontsize=10)
fig.savefig(plots / "02_horizontal_error.png", dpi=180)
plt.close(fig)

fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, constrained_layout=True)
for sat in satellites:
    selected = [row for row in measurements if row["norad_id"] == sat["norad_id"] and row["recorded_accepted"] == "1"]
    axes[0].scatter(values(selected, "time_s"), values(selected, "reference_apparent_offset_hz"), s=12, label=f"Accepted measured minus reference geometry: {sat['norad_id']}")
    axes[1].scatter(values(selected, "time_s"), values(selected, "prior_residual_hz"), s=12, label=sat["norad_id"])
rejected = [row for row in measurements if row["recorded_accepted"] != "1"]
if rejected:
    axes[1].scatter(values(rejected, "time_s"), values(rejected, "prior_residual_hz"), color="#c94032", marker="x", s=40, label="Original gate rejections")
axes[1].set_yscale("symlog", linthresh=30)
axes[0].plot(values(trace[1:], "time_s"), values(trace[1:], "oscillator_hz"), color="black", lw=1, label="Recorded fitted oscillator contribution")
axes[0].set(ylabel="Frequency offset (Hz)", title="RF bias fits also contain geometry, timing, orbit and transmitter effects")
axes[0].legend(fontsize=9)
axes[1].axhline(0, color="black", lw=.6)
axes[1].set_ylabel("Prior residual (Hz; symmetric log scale)")
axes[1].legend(title="NORAD", fontsize=9)
axes[2].plot(values(trace[1:], "time_s"), values(trace[1:], "epsilon_ppm"), color="#2459a7")
axes[2].set(xlabel="Reception time (s)", ylabel="Fitted fractional RF error (ppm)")
fig.savefig(plots / "03_doppler_and_oscillator.png", dpi=180)
plt.close(fig)

fig, axes = plt.subplots(2, 1, figsize=(12, 9), sharex=True, constrained_layout=True)
for ax, cases, title in [
    (axes[0], [("current", "Current model"), ("q_0.1", "Driving PSDs x 0.1"), ("q_0.01", "Driving PSDs x 0.01"), ("q_0", "Driving PSDs zero")], "Only oscillator driving PSDs changed; initial covariance stays fixed"),
    (axes[1], [("current", "Current model"), ("p0_0.1", "Initial oscillator variances x 0.1"), ("p0_0.01", "Initial oscillator variances x 0.01"), ("p0_10", "Initial oscillator variances x 10")], "Only initial oscillator covariance changed; driving PSDs stay fixed"),
]:
    for mode, label in cases:
        data = [row for row in trajectories if row["trial"] == mode + "_sigma100"]
        ax.plot(values(data, "time_s"), values(data, "position_error_m"), lw=1.3, label=label)
    ax.axhline(metrics["initial_position_error"], color="#777777", ls=":", label="Initial position error")
    ax.set(ylabel="ECEF error against reference (m)", title=title)
    ax.legend(fontsize=9)
axes[1].set_xlabel("Reception time (s)")
fig.suptitle("Offline sensitivity tests: same original observations, IDs, UTC, 100 Hz sigma, gate 25 and fixed height\nDiagnostic variants were not deployed", fontsize=10)
fig.savefig(plots / "04_oscillator_sensitivity.png", dpi=180)
plt.close(fig)

fig, axes = plt.subplots(3, 1, figsize=(12, 10), constrained_layout=True)
axes[0].plot(values(timeline, "first_sample_time_s"), values(timeline, "delivery_excess_since_first_s"), color="#2459a7", lw=1)
axes[0].set(xlabel="Nominal sample time (s)", ylabel="Callback excess elapsed time (s)", title="Host callback delivery elapsed time diverges from the nominal sample timeline")
for sat in satellites:
    data = [row for row in anchors if row["norad_id"] == sat["norad_id"]]
    axes[1].scatter(values(data, "time_s"), values(data, "best_along_orbit_time_shift_s"), s=25, label=f"Decoded XYZ / TLE best shift: {sat['norad_id']}")
if anchors:
    axes[1].plot(values(anchors, "time_s"), values(anchors, "callback_lateness_s"), color="black", ls="--", label="Host callback lateness")
axes[1].set(xlabel="Reception time (s)", ylabel="Diagnostic time shift (s)", title="Decoded 4-km positions are quantized; these shifts are not calibrated UTC")
axes[1].legend(fontsize=9)
for mode, label in [("0", "Original sample timeline plus constant shift"), ("1", "Callback-lateness hypothesis plus constant shift")]:
    data = [row for row in sweep if row["use_callback_lateness"] == mode]
    axes[2].plot(values(data, "constant_time_shift_s"), values(data, "accepted_only_residual_rms_hz"), label=label)
axes[2].set(xlabel="Diagnostic constant satellite-time shift (s)", ylabel="Same-data residual RMS (Hz)", title="Originally accepted measurements, at reference, fitting common RF bias/drift; no timestamp edits")
axes[2].legend(fontsize=9)
fig.savefig(plots / "05_timing_diagnostics.png", dpi=180)
plt.close(fig)

if args.recording:
    with (args.recording / "processing_profile.csv").open(newline="", encoding="utf-8-sig") as file:
        profile = list(csv.DictReader(file))
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True, constrained_layout=True)
    axes[0].plot(values(profile, "sample_time_end_s"), values(profile, "worker_elapsed_s"), lw=.7, label="Whole worker")
    axes[0].plot(values(profile, "sample_time_end_s"), values(profile, "frequency_estimation_and_log_s"), lw=.7, label="Frequency stage incl. logging")
    axes[0].axhline(metrics["USB_block_duration"], color="black", ls="--", label="Nominal block arrival interval")
    axes[0].set_yscale("log")
    axes[0].set(ylabel="Elapsed wall time per block (s)", title="Recorded processing time; elapsed time can include suspension or IO waits")
    axes[0].legend(fontsize=9)
    axes[1].plot(values(profile, "sample_time_end_s"), values(profile, "completion_lag_s"), lw=.8, label="Arrival-to-completion lag")
    axes[1].axhline(2, color="black", ls="--", label="Configured 2 s stop limit")
    axes[1].set_yscale("symlog", linthresh=.1)
    failed = [row for row in profile if row["outcome"] != "OK"]
    if failed:
        axes[1].scatter(values(failed, "sample_time_end_s"), values(failed, "completion_lag_s"), marker="x", color="#c94032", s=50, label="Failing block")
    axes[1].set(xlabel="Nominal sample time (s)", ylabel="Completion lag (s; symmetric log scale)")
    axes[1].legend(fontsize=9)
    fig.savefig(plots / "06_processing_diagnostics.png", dpi=180)
    plt.close(fig)
print(f"Saved diagnostic plots in {plots}")
