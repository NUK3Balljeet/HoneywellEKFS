"""Plot existing C++ field-test review outputs; no tracking or EKF calculations."""
from pathlib import Path
import argparse
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter
import pandas as pd

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--analysis", type=Path, default=ROOT / "analysis_final")
args = parser.parse_args()
source = ROOT / "live_stationary_02"
out = args.analysis
plots = out / "plots"
plots.mkdir(exist_ok=True)
plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "figure.dpi": 120,
                     "savefig.dpi": 160, "axes.grid": True, "grid.alpha": .22})

frequency = pd.read_csv(source / "frequency_measurements_utc.csv")
measurements = pd.read_csv(source / "channel3_measurements.csv")
ira = pd.read_csv(source / "decoded_ira_cleaner_review.csv")
health = pd.read_csv(source / "live_status.csv")
original = pd.read_csv(source / "stationary_position_estimates.csv")
innovations = pd.read_csv(source / "doppler_innovations.csv")
comparison = pd.read_csv(out / "doppler_comparison.csv")
trials = pd.read_csv(out / "replay_trajectories.csv")
results = pd.read_csv(out / "replay_results.csv").set_index("trial")
phase = frequency[(frequency.estimator_kind == "phase_regression") &
                  (frequency.quality_flag == "PASS_TONE_COHERENCE")]
associated = measurements[measurements.association_status == "IRA_seeded_Channel3_frequency_association"]
ekf_points = measurements[measurements.candidate_id.isin(innovations.candidate_id)]
corrected = trials[trials.trial == "corrected_longitude_only"]
recorded = trials[trials.trial == "recorded_positive_longitude"]
f3 = 1626000000 + 5 * 500000 / 24

def finish(fig, name, footer):
    fig.text(.5, .012, footer, ha="center", va="bottom", fontsize=9)
    fig.tight_layout(rect=(0, .045, 1, .955))
    fig.savefig(plots / name)
    plt.close(fig)

# Review recorded measurements and show that backlog grew before acquisition stopped.
fig, axes = plt.subplots(3, 1, figsize=(12, 11), sharex=True)
fig.suptitle("First stationary field test: RF measurements and processing backlog", fontsize=15)
axes[0].scatter(phase.measurement_time_relative_s, phase.measured_frequency_hz / 1e6,
                s=13, color=".65", label="PASS phase-frequency candidates")
axes[0].scatter(ira.time_ms / 1000, ira.frequency_hz / 1e6,
                s=52, marker="*", color="tab:orange", label="Decoded IRA header ID 13")
axes[0].scatter(ekf_points.time_s, ekf_points.rf_frequency_hz / 1e6,
                s=20, color="tab:blue", label="39 observations used by EKF")
axes[0].set(ylabel="Received RF (MHz)", ylim=(1626, 1626.5), title="Recorded received frequencies")
axes[0].yaxis.set_major_formatter(ScalarFormatter(useOffset=False))
axes[0].legend(loc="upper right", fontsize=9)
near3 = measurements[(measurements.rf_frequency_hz - f3).abs() <= 50000]
axes[1].scatter(near3.time_s, (near3.rf_frequency_hz - f3) / 1000,
                s=15, color=".65", label="Candidates near nominal Channel 3")
axes[1].scatter(associated.time_s, (associated.rf_frequency_hz - f3) / 1000,
                s=22, color="tab:green", label="IRA-seeded confirmed radio associations")
axes[1].scatter(ekf_points.time_s, (ekf_points.rf_frequency_hz - f3) / 1000,
                s=35, facecolors="none", edgecolors="tab:blue", label="EKF observations")
axes[1].set(ylabel="RF minus nominal Ch 3 (kHz)", title="One satellite identity became available; other candidates remain unassigned")
axes[1].legend(fontsize=9, loc="center left")
axes[2].plot(health.received_time_s, health.processing_lag_s, color="tab:blue", label="Processing lag")
axes[2].axhline(2, color="tab:red", linestyle="--", label="Separate 2 s lag limit")
queue = axes[2].twinx()
queue.plot(health.received_time_s, health.queue_blocks, color="tab:orange", alpha=.8, label="Queue depth")
queue.axhline(16, color="tab:orange", linestyle=":", label="16-block capacity")
queue.set(ylabel="Queued USB blocks", ylim=(0, 18))
axes[2].set(xlabel="Time since IQ sample zero (s)", ylabel="Processing lag (s)", ylim=(0, 2.2), xlim=(0, 122),
            title="Queue reached capacity; 119.488 seconds of IQ were saved")
lines = axes[2].get_lines() + queue.get_lines()
axes[2].legend(lines, [line.get_label() for line in lines], loc="upper left", fontsize=9)
finish(fig, "01_measurements_and_realtime.png",
       "Measured UTC is software-estimated. IRA ID 13 was matched to NORAD 43577 (IRIDIUM 164).")

# Compare geometric Doppler with the measured offset and the clock state fit.
fig, axes = plt.subplots(3, 2, figsize=(14, 12))
fig.suptitle("Doppler fitting does not establish a correct receiver position", fontsize=15)
t = comparison.time_s
axes[0, 0].plot(t, comparison.measured_doppler_hz / 1000, "o-", ms=3, label="Measured Channel 3 offset")
axes[0, 0].plot(t, comparison.geometry_at_reference_hz / 1000, label="Geometry at actual test location")
axes[0, 0].plot(t, comparison.geometry_at_recorded_seed_hz / 1000, label="Geometry at incorrect +93 deg seed")
axes[0, 0].set(ylabel="Doppler / offset (kHz)", title="Same satellite; receiver location changes predicted Doppler")
axes[0, 0].legend(fontsize=8)
axes[0, 1].plot(t, comparison.apparent_residual_at_reference_hz / 1000, label="Measured minus geometry at reference")
axes[0, 1].plot(t, comparison.recorded_oscillator_contribution_hz / 1000, label="Original EKF clock contribution")
axes[0, 1].plot(corrected.time_s, corrected.epsilon_ppm * f3 / 1e9, "--", label="Corrected-sign replay clock contribution")
axes[0, 1].set(ylabel="Frequency contribution (kHz)", title="Clock states absorb much of the position-model disagreement")
axes[0, 1].legend(fontsize=8)
axes[1, 0].plot(t, comparison.recorded_prior_residual_hz, "o-", ms=3, label="Original run")
axes[1, 0].plot(corrected.time_s, corrected.prior_residual_hz, "o--", ms=3, label="Corrected-sign replay")
axes[1, 0].axhline(0, color=".5", lw=.7)
axes[1, 0].set_yscale("symlog", linthresh=100)
axes[1, 0].set(ylabel="Prior residual (Hz; symlog)", title="Original first residual was -9,150 Hz, yet passed the NIS gate")
axes[1, 0].legend(fontsize=9)
axes[1, 1].plot(t, comparison.recorded_nis, "o-", ms=3, label="Original run: all 39 accepted")
axes[1, 1].plot(corrected.time_s, corrected.nis, "o--", ms=3, label="Corrected-sign replay")
axes[1, 1].axhline(25, color="tab:red", linestyle="--", label="NIS gate = 25")
axes[1, 1].set(ylabel="NIS", ylim=(-.5, 27), title="Acceptance measures consistency with assumed uncertainty")
axes[1, 1].legend(fontsize=9)
axes[2, 0].plot(t, comparison.reference_elevation_deg, label="At actual location")
axes[2, 0].plot(t, comparison.recorded_seed_elevation_deg, label="At incorrect +93 deg seed")
axes[2, 0].axhline(0, color=".5", linestyle="--")
axes[2, 0].set(ylabel="Satellite elevation (deg)", title="Incorrect seed even puts the satellite below its horizon")
axes[2, 0].legend(fontsize=9)
axes[2, 1].plot(recorded.time_s, recorded.epsilon_ppm, label="Original run")
axes[2, 1].plot(corrected.time_s, corrected.epsilon_ppm, label="Corrected-sign replay")
axes[2, 1].set(ylabel="Estimated fractional RF bias (ppm)", title="These are conditional model estimates, not oscillator calibration")
axes[2, 1].legend(fontsize=9)
for axis in axes.flat:
    axis.set_xlabel("Time since IQ sample zero (s)")
finish(fig, "02_doppler_and_clock.png",
       "Same 39 observations and original filter settings. Geometry uses saved sample UTC and the matching TLE snapshot; real orbit/TX/time errors remain.")

# Repeat identical observations from several nearby guesses. Reference position
# is used to assess errors; it is not inserted as a navigation observation.
fig, axes = plt.subplots(2, 2, figsize=(13, 10))
fig.suptitle("Seed sensitivity: this short one-satellite run did not recover position", fontsize=15)
labels = {
    "corrected_longitude_only": "Corrected longitude sign",
    "reference_plus_1km_north": "Start 1 km north",
    "reference_minus_1km_north": "Start 1 km south",
    "reference_plus_1km_east": "Start 1 km east",
    "reference_minus_1km_east": "Start 1 km west",
}
colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
for (key, label), color in zip(labels.items(), colors):
    part = trials[trials.trial == key]
    # Final displacement is only a few metres on this kilometre-scale view.
    axes[0, 0].scatter(part.iloc[-1].east_from_reference_m, part.iloc[-1].north_from_reference_m,
                        s=65, color=color, label=label)
    axes[0, 1].plot(part.time_s, part.ecef_error_m, color=color, label=label)
axes[0, 0].scatter(0, 0, marker="*", s=160, color="black", label="Reference test location")
axes[0, 0].set(xlabel="East from reference (m)", ylabel="North from reference (m)",
               title="Final positions from nearby initial guesses", xlim=(-1200, 1200), ylim=(-1200, 1200))
axes[0, 0].set_aspect("equal", adjustable="box")
axes[0, 0].legend(fontsize=7, loc="center left", bbox_to_anchor=(1.01, .5))
axes[0, 1].set(xlabel="Time since IQ sample zero (s)", ylabel="3D ECEF distance from reference (m)",
               title="Errors remain near their starting values", ylim=(750, 1050))
axes[0, 1].legend(fontsize=8)
axes[1, 0].plot(recorded.time_s, recorded.displacement_from_seed_m, label="Original +93 deg run")
axes[1, 0].plot(corrected.time_s, corrected.displacement_from_seed_m, label="Corrected-sign replay")
axes[1, 0].set(xlabel="Time since IQ sample zero (s)", ylabel="3D change from input guess (m)",
               title="The estimate changes by only a few metres", ylim=(0, 5))
axes[1, 0].legend(fontsize=9)
axes[1, 1].plot(recorded.time_s, recorded.sigma_x_m, label="Original: ECEF X sigma")
axes[1, 1].plot(corrected.time_s, corrected.sigma_x_m, "--", label="Corrected-sign: ECEF X sigma")
axes[1, 1].axhline(1000, color=".5", linestyle=":", label="Initial per-axis sigma = 1,000 m")
axes[1, 1].set(xlabel="Time since IQ sample zero (s)", ylabel="Position standard deviation (m)",
               title="Conditional position uncertainty barely decreases", ylim=(0, 1100))
axes[1, 1].legend(fontsize=9, loc="lower right")
finish(fig, "03_position_seed_sensitivity.png",
       "Reference: 44.98737 N, -93.23177 longitude, 279 m ellipsoidal. Corrected-sign error: 850.5 m initially, 849.6 m finally. No production settings were changed.")
print(f"Saved three review figures to {plots}")
