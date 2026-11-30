"""Plot existing C++ calibration results. No fitting or EKF tuning occurs here."""
from pathlib import Path
import argparse
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder
    output = folder / "plots"
    output.mkdir(exist_ok=True)
    channels = [f"{sensor}_{axis}" for sensor in ("accel", "gyro") for axis in "xyz"]
    channels += ["altitude", "pressure", "mag_x", "mag_y", "mag_z"]
    stats = pd.read_csv(folder / "channel_statistics.csv").set_index("channel")
    summary = pd.read_csv(folder / "summary.csv").set_index("channel")
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.2})

    def save(fig, name):
        fig.savefig(output / name, dpi=155, bbox_inches="tight")
        plt.close(fig)

    def panels(title):
        fig, axes = plt.subplots(4, 3, figsize=(15, 12), constrained_layout=True)
        fig.suptitle(title)
        for axis in axes.flat[len(channels):]:
            axis.set_visible(False)
        return fig, axes.flat

    drift = pd.read_csv(folder / "drift.csv")
    fig, axes = panels("Observed 1-second means: confirmed fixed pose and fixed height\n"
                       "Offsets from full-record apparent means; temperature is DPS310, not BNO die")
    for axis, name in zip(axes, channels):
        data = drift[drift.channel == name]
        axis.plot(data.time_s / 60, data.mean_output - stats.loc[name, "apparent_mean"], lw=0.6)
        axis.set(title=name, xlabel="Elapsed time (min)", ylabel=f"Mean deviation ({stats.loc[name, 'unit']})")
        other = axis.twinx()
        other.plot(data.time_s / 60, data.DPS_temperature_C, color="tab:orange", alpha=0.4, lw=0.5)
        other.set_ylabel("DPS temperature (°C)", color="tab:orange", fontsize=7)
    save(fig, "01_drift_and_temperature.png")

    acf = pd.read_csv(folder / "autocorrelation.csv")
    fig, axes = panels("Autocorrelation from pairs matched by actual elapsed lag\n"
                       "Pair counts are dependent; long-lag estimates are descriptive")
    for axis, name in zip(axes, channels):
        for label, data in acf[acf.channel == name].groupby("residual_type", sort=False):
            axis.semilogx(data.mean_actual_lag_s, data.normalized_covariance, ".-", label=label, ms=3)
        axis.axhline(0, color="black", lw=0.4)
        axis.set(title=name, xlabel="Actual lag (s)", ylabel="Normalized covariance")
    axes[0].legend(fontsize=7)
    save(fig, "02_actual_time_autocorrelation.png")

    averaging = pd.read_csv(folder / "multiscale_averaging.csv")
    fig, axes = panels("Averaging-time dependence: actual-time observed-sample means\n"
                       "Allan-style adjacent differences; NOT standard uniform-sampling Allan deviation")
    for axis, name in zip(axes, channels):
        data = averaging[averaging.channel == name]
        axis.loglog(data.window_s, data.Allan_style_deviation, ".-", label="Observed adjacent-window deviation")
        # The C++ output contains the exact iid averaging weight for each window.
        # This is only a reference curve, not an assumption that the data are iid.
        native_r = summary.loc[name, "white_q"] / stats.loc[name, "median_dt_s"] if name.startswith(("accel_", "gyro_", "mag_")) else float("nan")
        if pd.notna(native_r):
            axis.loglog(data.window_s, (native_r * data.iid_white_average_weight) ** 0.5,
                        "--", label="Local white-band reference (conditional)")
        axis.set(title=name, xlabel="Window duration (s)", ylabel=f"Deviation ({stats.loc[name, 'unit']})")
    axes[0].legend(fontsize=6)
    save(fig, "03_multiscale_averaging.png")

    spectra = pd.read_csv(folder / "spectra.csv")
    fig, axes = panels("One-sided output spectra, with distinct acquisition supports\n"
                       "Low-frequency curves describe 1-s window statistics; native curves use gap-free local windows")
    for axis, name in zip(axes, channels):
        for label, data in spectra[(spectra.channel == name) & (spectra.frequency_hz > 0)].groupby("process", sort=False):
            axis.loglog(data.frequency_hz, data.one_sided_PSD, lw=0.7, label=label)
        axis.set(title=name, xlabel="Frequency (Hz)", ylabel=f"PSD ({stats.loc[name, 'unit']})²/Hz")
    axes[0].legend(fontsize=6)
    save(fig, "04_output_spectra.png")

    residuals = pd.read_csv(folder / "model_residuals.csv")
    fig, axes = panels("Selected model: standardized one-step innovations of 4-s averages\n"
                       "Conditional Gaussian fits; zero mean and unit scale do not establish whiteness")
    for axis, name in zip(axes, channels):
        data = residuals[residuals.channel == name]
        axis.plot(data.time_s / 60, data.standardized_innovation, lw=0.45)
        axis.axhline(0, color="black", lw=0.4)
        axis.set(title=f"{name}: {summary.loc[name, 'selected_model']}", xlabel="Elapsed time (min)", ylabel="Standardized innovation")
    save(fig, "05_model_innovations.png")

    fig, axes = panels("Selected model predictions of observed 4-s means\n"
                       "Predictions contain past-data conditioning; this is not independent validation")
    for axis, name in zip(axes, channels):
        data = residuals[residuals.channel == name]
        center = stats.loc[name, "apparent_mean"]
        axis.plot(data.time_s / 60, data.bin_mean - center, ".", ms=1.5, label="Observed")
        axis.plot(data.time_s / 60, data.one_step_prediction - center, lw=0.7, label="One-step prediction")
        axis.set(title=name, xlabel="Elapsed time (min)", ylabel=f"Deviation ({stats.loc[name, 'unit']})")
    axes[0].legend(fontsize=7)
    save(fig, "06_model_predictions.png")

    profiles = pd.read_csv(folder / "tau_profiles.csv")
    fig, axes = panels("GM correlation-time profile likelihood, allowing a white component\n"
                       "Dashed line: conditional 95% profile threshold; flat curves do not identify a time constant")
    for axis, name in zip(axes, channels):
        data = profiles[profiles.channel == name].sort_values("tau_s")
        axis.semilogx(data.tau_s, data.delta_negative_log_likelihood, lw=0.8)
        axis.axhline(1.920729410347, ls="--", color="black", lw=0.7)
        axis.set(title=name, xlabel="Candidate τ (s)", ylabel="Δ negative log likelihood", ylim=(-0.05, 8))
    save(fig, "07_GM_tau_profiles.png")

    hysteresis = pd.read_csv(folder / "temperature_hysteresis.csv")
    fig, axes = panels("Temperature association and time confounding\n"
                       "Means at similar DPS temperatures before/after its minimum; association is not causation")
    for axis, name in zip(axes, channels):
        for label, data in hysteresis[hysteresis.channel == name].groupby("phase", sort=False):
            data = data[data.time_bins >= 3]
            axis.plot(data.DPS_temperature_bin_C, data.mean_output - stats.loc[name, "apparent_mean"], ".-", ms=3, lw=0.6, label=label)
        axis.set(title=name, xlabel="DPS temperature bin (°C)", ylabel=f"Mean deviation ({stats.loc[name, 'unit']})")
    axes[0].legend(fontsize=6)
    save(fig, "08_temperature_hysteresis.png")

    fits = pd.read_csv(folder / "subrecord_fits.csv")
    rebin = pd.read_csv(folder / "rebin_fits.csv")
    fig, axes = panels("Bias-driving PSD sensitivity to sub-recording and averaging support\n"
                       "Same stochastic/deterministic form as whole-record selection; values remain exploratory")
    for axis, name in zip(axes, channels):
        selected = summary.loc[name, "selected_model"]
        data = fits[(fits.channel == name) & (fits.stochastic_model == selected)]
        if selected == "white":
            axis.text(0.5, 0.5, "Slow bias process not selected", transform=axis.transAxes, ha="center")
        else:
            axis.semilogy(range(1, len(data) + 1), data.driving_PSD, "o-", ms=3, label="4-s bins / record sixth")
            axis.axhline(summary.loc[name, "bias_q"], label="Full record, 4-s bins", lw=0.7)
            for _, row in rebin[rebin.channel == name].iterrows():
                axis.axhline(row.driving_PSD, ls="--", lw=0.7, label=f"Full record, {row.bin_width_s:g}-s bins")
        axis.set(title=name, xlabel="Sub-recording (six equal elapsed spans)", ylabel="Bias-driving PSD (signal unit)²/s")
    axes[0].legend(fontsize=6)
    save(fig, "09_bias_model_stability.png")

    timing = pd.read_csv(folder / "timing.csv")
    internal = pd.read_csv(folder / "fusion_consistency.csv")
    fig, axes = plt.subplots(3, 2, figsize=(14, 10), constrained_layout=True)
    fig.suptitle("Recording clock and internal fusion diagnostics\nFusion gravity/orientation are not independent attitude truth")
    axes[0, 0].plot(timing.elapsed_s / 60, timing.dt_s * 1000, ".", ms=0.5)
    axes[0, 0].set(xlabel="Elapsed time (min)", ylabel="Actual interval (ms)")
    for field in ("missing_before", "rollover"):
        marks = timing[timing[field] > 0]
        for value in marks.elapsed_s / 60:
            axes[0, 0].axvline(value, lw=0.8, label=field)
    axes[0, 0].legend()
    axes[0, 1].hist(timing.dt_s * 1000, bins=80)
    axes[0, 1].set(xlabel="Actual interval (ms)", ylabel="Count")
    for field in ("accel_norm", "gravity_norm"):
        axes[1, 0].plot(internal.time_s / 60, internal[field], lw=0.6, label=field)
    axes[1, 0].set(xlabel="Elapsed time (min)", ylabel="Norm (m/s²)")
    axes[1, 0].legend()
    for field in ("accel_minus_gravity_x", "accel_minus_gravity_y", "accel_minus_gravity_z"):
        axes[1, 1].plot(internal.time_s / 60, internal[field], lw=0.5, label=field)
    axes[1, 1].set(xlabel="Elapsed time (min)", ylabel="Acceleration − internal gravity (m/s²)")
    axes[1, 1].legend(fontsize=7)
    axes[2, 0].plot(internal.time_s / 60, internal.internal_angle_from_first_deg, lw=0.7)
    axes[2, 0].set(xlabel="Elapsed time (min)", ylabel="Internal orientation change (deg)")
    axes[2, 1].plot(internal.time_s / 60, internal.quaternion_norm, lw=0.7)
    axes[2, 1].set(xlabel="Elapsed time (min)", ylabel="Printed quaternion norm")
    save(fig, "10_clock_and_internal_fusion.png")

    fig, axes = panels("Model innovation distributions\n"
                       "Gaussian reference is a diagnostic, not a fitted or validated sensor law")
    x = [i / 20 for i in range(-100, 101)]
    gaussian = [math.exp(-v * v / 2) / math.sqrt(2 * math.pi) for v in x]
    for axis, name in zip(axes, channels):
        data = residuals[residuals.channel == name]
        axis.hist(data.standardized_innovation, bins=60, density=True, alpha=0.6)
        axis.plot(x, gaussian, lw=0.8, label="N(0,1) reference")
        axis.set(title=name, xlabel="Standardized innovation", ylabel="Density")
    axes[0].legend(fontsize=7)
    save(fig, "11_innovation_distributions.png")

    stability = pd.read_csv(folder / "white_noise_by_minute.csv")
    fig, axes = panels("Native white-band candidate stability across 60-s blocks\n"
                       "3.125–9.375 Hz local spectra; no gap-spanning native FFT windows")
    for axis, name in zip(axes, channels):
        for label, data in stability[stability.channel.isin([name, name + "_excursion_sensitivity"])].groupby("channel", sort=False):
            axis.plot(data.start_s / 60, data.white_q_candidate, lw=0.7, label=label)
        axis.set(title=name, xlabel="Elapsed time (min)", ylabel="Local q candidate (signal unit)² s")
        if name in ("pressure", "altitude"):
            axis.text(0.5, 0.5, "No native regular-window white PSD estimate", transform=axis.transAxes, ha="center", fontsize=7)
    axes[0].legend(fontsize=6)
    save(fig, "12_local_white_band_stability.png")
    print(f"Saved 12 diagnostic figures in {output}")


if __name__ == "__main__":
    main()
