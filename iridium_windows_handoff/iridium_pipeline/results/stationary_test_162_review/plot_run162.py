"""Plot the C++ review results. No production processing or settings are changed."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FormatStrFormatter
import pandas as pd

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "live_stationary_162"
OUT = ROOT / "analysis_final"
plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .2})
profile = pd.read_csv(SOURCE / "processing_profile.csv")
positions = pd.read_csv(SOURCE / "stationary_position_estimates.csv")
geometry = pd.read_csv(OUT / "doppler_geometry.csv")
trajectories = pd.read_csv(OUT / "diagnostic_trajectories.csv")
trials = pd.read_csv(OUT / "diagnostic_trials.csv")
metrics = pd.read_csv(OUT / "metrics.csv").set_index("metric")["value"]

# Each x coordinate is reception/sample time, not processing-completion time.
fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, constrained_layout=True)
t = profile.sample_time_end_s
axes[0].plot(t, profile.worker_elapsed_s * 1000, lw=.6, alpha=.75, label="Whole worker block")
axes[0].plot(t, profile.frequency_estimation_and_log_s * 1000, lw=.6, alpha=.75, label="Frequency stage")
axes[0].axhline(metrics["USB_block_duration"] * 1000, color="black", ls="--", label="64.76 ms per arriving block")
axes[0].set(ylabel="Wall time (ms)", title="Run 162: measured processing time and accumulating backlog")
axes[0].legend(loc="upper left", ncol=3)
axes[1].plot(t, profile.queue_wait_s, label="Waiting in queue")
axes[1].plot(t, profile.completion_lag_s, lw=1, label="Arrival-to-completion delay")
axes[1].axhline(2, color="black", ls="--", label="Configured stop limit")
axes[1].scatter(t.iloc[-1], profile.completion_lag_s.iloc[-1], s=35, color="red", zorder=5)
axes[1].set(ylabel="Delay (s)", ylim=(0, 2.2))
axes[1].legend(loc="upper left", ncol=3)
axes[2].plot(t, profile.queue_blocks_at_start, lw=1)
axes[2].axhline(32, color="black", ls="--", label="Queue capacity: 32 blocks")
axes[2].set(xlabel="Recording-relative sample time (s)", ylabel="Queued blocks", ylim=(0, 34))
axes[2].legend(loc="upper left")
fig.savefig(OUT / "processing_diagnostics.png", dpi=170)
plt.close(fig)

# Separate coordinate movement from accuracy and uncertainty. Ground reference
# comes from the operator, with no independent survey uncertainty supplied.
actual = trajectories[trajectories.trial == "current_sigma100"]
fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, constrained_layout=True)
axes[0].plot(actual.time_s, actual.position_error_m, marker=".", label="Recorded/current-model ECEF position error")
axes[0].axhline(metrics["initial_position_error"], color="black", ls="--", label="Initial error: 869.20 m")
axes[0].set(ylabel="Position error (m)", title="Run 162: 35 accepted measurements, one satellite, 51.12-second arc")
axes[0].legend(loc="best")
axes[1].scatter(geometry.time_s, geometry.measured_minus_reference_geometry_hz, s=18, label="Measured Doppler minus geometry at antenna location")
axes[1].plot(geometry.time_s, geometry.recorded_epsilon_hz, color="C1", label="Estimated oscillator contribution")
axes[1].set(ylabel="Frequency difference (Hz)")
axes[1].legend(loc="best")
axes[2].plot(positions.time_s, positions.sigma_x_m, label="ECEF X")
axes[2].plot(positions.time_s, positions.sigma_y_m, label="ECEF Y")
axes[2].plot(positions.time_s, positions.sigma_z_m, label="ECEF Z")
axes[2].axhline(1000, color="black", ls="--", label="Initial standard deviation")
axes[2].set(xlabel="Recording-relative sample time (s)", ylabel="Position standard deviation (m)", ylim=(999.965, 1000.003))
axes[2].yaxis.set_major_formatter(FormatStrFormatter("%.3f"))
axes[2].legend(loc="best", ncol=4)
fig.get_layout_engine().set(rect=(0, .055, 1, .94))
fig.text(.5, .012, "Antenna reference: 44.987771 N, -93.234431 longitude, 279 m ellipsoidal height.\n"
         "Frequency residuals also contain transmitter, orbit and timing effects; this is not independent oscillator calibration.", ha="center", fontsize=9)
fig.savefig(OUT / "navigation_diagnostics.png", dpi=170)
plt.close(fig)

# Compare model changes on exactly the same observations and original NIS gate.
# Use separate panels because making coordinates move does not establish accuracy.
labels = {
    "current_sigma100": "Current oscillator / 100 Hz",
    "current_sigma10": "Current oscillator / 10 Hz",
    "fixed_zero_sigma100": "Oscillator fixed zero / 100 Hz (all rejected)",
    "constant_bias_sigma100": "Constant bias only / 100 Hz",
    "constant_bias_sigma10": "Constant bias only / 10 Hz",
}
fig, axes = plt.subplots(2, 1, figsize=(12, 9), constrained_layout=True)
for key, label in labels.items():
    rows = trajectories[trajectories.trial == key]
    axes[0].plot(rows.time_s, rows.position_error_m, marker=".", ms=3, label=label)
axes[0].axhline(metrics["initial_position_error"], color="black", ls="--", lw=.8)
axes[0].set(xlabel="Recording-relative sample time (s)", ylabel="ECEF error against antenna reference (m)",
            title="Offline sensitivity tests: greater movement did not improve position recovery")
axes[0].legend(fontsize=9, loc="upper left")
names = [name.replace("_sigma", "\nsigma = ").replace("_", " ") for name in trials.trial]
axes[1].bar(range(len(trials)), trials.accepted, label="Accepted")
axes[1].bar(range(len(trials)), trials.rejected, bottom=trials.accepted, label="Rejected")
axes[1].set_xticks(range(len(trials)), names, rotation=25, ha="right", fontsize=8)
axes[1].set(ylabel="Doppler measurements", ylim=(0, 40))
axes[1].legend(loc="upper right")
fig.savefig(OUT / "model_comparison.png", dpi=170)
plt.close(fig)
print("Saved three run-162 diagnostic figures.")
