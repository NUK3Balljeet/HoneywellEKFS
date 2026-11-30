"""Plot C++ calibration outputs; no estimation or calibration fitting in Python."""
import csv
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter

root = Path(sys.argv[1])
plots = root / "plots"
plots.mkdir(exist_ok=False)

def rows(name):
    with (root / name).open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def values(data, key, scale=1):
    return [float(r[key]) * scale for r in data]

def finish(fig, name):
    for ax in fig.axes:
        ax.grid(True, alpha=.25)
        if ax.get_yscale() == "linear":
            ax.yaxis.set_major_formatter(ScalarFormatter(useOffset=False))
    fig.tight_layout()
    fig.savefig(plots / name, dpi=170)
    plt.close(fig)

f = rows("frequency_1s.csv")
p = rows("holdout_predictions.csv")
fits = rows("linear_fits.csv")
a = rows("allan_deviation.csv")
innov = rows("phase_model_innovations.csv")
ac = rows("innovation_autocorrelation.csv")
t = values(f, "time_s", 1/60)

fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
axes[0].plot(t, values(f, "bias_ppm"), lw=.8, label="1 s phase regression")
axes[0].plot(t, values(p, "full_linear_fit_hz", .2), label="Full-hour linear fit")
axes[0].set_ylabel("Reported frequency error (ppm)")
axes[0].set_title("5 MHz reference: relative oscillator error; HF-to-L-band transfer provisional")
axes[0].legend()
axes[1].plot(t, values(f, "epsilon", 1625800000), lw=.8)
axes[1].set_ylabel("Equivalent offset at 1625.8 MHz (Hz)")
axes[1].set_xlabel("Time since capture start (min)")
finish(fig, "01_frequency_bias.png")

local = [r for r in fits if float(r["end_s"])-float(r["begin_s"]) == 300]
fig, axes = plt.subplots(2, 1, figsize=(11, 8))
axes[0].plot(values(local, "center_s", 1/60), values(local, "drift_hz_s", 1/5), "o-")
axes[0].axhline(0, color="black", lw=.7)
axes[0].set_ylabel("Local 5 min drift (ppm/s)")
axes[0].set_title("Drift changes and short-window estimator noise")
axes[0].set_xlabel("Time since capture start (min)")
axes[1].plot(t, values(f, "short_1p9ms_frequency_sd_hz"), lw=.7)
axes[1].set_ylabel("Within-second short-window SD (Hz at 5 MHz)")
axes[1].set_xlabel("Time since capture start (min)")
finish(fig, "02_drift_and_short_window_noise.png")

fig, ax = plt.subplots(figsize=(10, 6))
ax.loglog(values(a, "tau_s"), values(a, "raw_adev_fractional"), "o-", label="Raw frequency")
ax.loglog(values(a, "tau_s"), values(a, "detrended_adev_fractional"), "o-", label="Full-hour linear trend removed")
ax.loglog(values(a, "tau_s"), values(a, "clean_adev_fractional"), "o-", label="Intervals crossing flagged phase event excluded")
ax.set_xlabel("Averaging time (s)")
ax.set_ylabel("Overlapping Allan deviation (fractional)")
ax.set_title("Relative frequency stability; long averaging times have few independent intervals")
ax.legend()
finish(fig, "03_allan_deviation.png")

fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
axes[0].plot(t, values(p, "measured_error_hz"), label="Measured", lw=.8)
axes[0].plot(t, values(p, "first_half_linear_prediction_hz"), label="Fit first 30 min, predict remaining 30 min")
axes[0].axvline(30, color="black", ls="--")
axes[0].set_ylabel("Frequency error (Hz at 5 MHz)")
axes[0].set_title("Held-out test of a constant drift calibration")
axes[0].legend()
axes[1].plot(t, [float(r["measured_error_hz"])-float(r["first_half_linear_prediction_hz"]) for r in p], lw=.8)
axes[1].axvline(30, color="black", ls="--")
axes[1].axhline(0, color="black", lw=.7)
axes[1].set_ylabel("Measured minus prediction (Hz)")
axes[1].set_xlabel("Time since capture start (min)")
finish(fig, "04_holdout_prediction.png")

fig, axes = plt.subplots(2, 1, figsize=(11, 8))
axes[0].plot(values(innov, "time_s", 1/60), values(innov, "normalized_innovation"), lw=.6)
axes[0].set_ylabel("Normalized phase innovation")
axes[0].set_xlabel("Time since capture start (min)")
axes[0].set_title("Oscillator process-model diagnostics; correlated innovations indicate mismatch")
axes[1].plot(values(ac, "lag_s"), values(ac, "correlation"))
axes[1].set_ylabel("Innovation autocorrelation")
axes[1].set_xlabel("Lag (s)")
finish(fig, "05_process_model_diagnostics.png")

fig, axes = plt.subplots(3, 1, figsize=(11, 10), sharex=True)
axes[0].plot(t, values(f, "coherent_amplitude_counts"))
axes[0].set_ylabel("100 us coherent amplitude (counts)")
axes[0].set_title("Raw-signal health (all samples examined; acquisition UTC accuracy unverified)")
axes[1].plot(t, values(f, "mean_i_counts"), label="I")
axes[1].plot(t, values(f, "mean_q_counts"), label="Q")
axes[1].set_ylabel("ADC mean (counts)")
axes[1].legend()
axes[2].plot(t, values(f, "phase_fit_residual_cycles"))
axes[2].set_ylabel("1 s linear phase-fit RMS (cycles)")
axes[2].set_xlabel("Time since capture start (min)")
finish(fig, "06_signal_quality.png")
if (root / "phase_event_detail.csv").exists():
    event = rows("phase_event_detail.csv")
    fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    axes[0].plot(values(event, "time_relative_s", 1000), [float(r["phase_cycles"])-float(r["pre_step_linear_prediction_cycles"]) for r in event])
    axes[0].set_ylabel("Phase minus pre-event trend (cycles)")
    axes[0].set_title("Unexplained phase step at 1556.979 s; operator reports no adjustments")
    axes[1].plot(values(event, "time_relative_s", 1000), values(event, "coherent_amplitude_counts"))
    axes[1].set_ylabel("10 us coherent amplitude (counts)")
    axes[1].set_xlabel("Time relative to detected step (ms)")
    finish(fig, "07_phase_disturbance.png")
print(plots)
