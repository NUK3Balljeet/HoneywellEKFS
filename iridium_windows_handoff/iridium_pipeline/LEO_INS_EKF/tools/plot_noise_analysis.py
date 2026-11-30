"""Plot CSV results computed by the C++ noise analyzer; no parameter fitting here."""
from pathlib import Path
import os
import sys

# Keep Matplotlib's writable cache with these analysis outputs.
os.environ.setdefault("MPLCONFIGDIR", str(Path(sys.argv[1]).resolve() / ".matplotlib-cache"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def main():
    folder = Path(sys.argv[1])
    spectra = pd.read_csv(folder / "welch_spectra.csv")
    profiles = pd.read_csv(folder / "tau_profiles.csv")
    estimates = pd.read_csv(folder / "sensor_noise_estimates.csv")
    series = pd.read_csv(folder / "fitted_series.csv")

    # Original frequency bins only: no padding/interpolation suggests extra data.
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.7))
    for ax, prefix, title, unit in zip(
        axes, ["accel_", "gyro_", "mag_"],
        ["Accelerometer", "Gyroscope", "Magnetometer"],
        ["(m/s²)²/Hz", "(rad/s)²/Hz", "T²/Hz"],
    ):
        for name, rows in spectra[spectra.channel.str.startswith(prefix)].groupby("channel"):
            rows = rows[rows.frequency_hz > 0]
            ax.loglog(rows.frequency_hz, rows.one_sided_psd, "o-", markersize=4, label=name)
        ax.axvspan(3.125, 9.375, alpha=0.12, color="grey", label="Candidate averaging band")
        ax.set(title=title, xlabel="Frequency (Hz)", ylabel=f"One-sided PSD ({unit})")
        ax.grid(True, which="both", alpha=0.25)
        ax.legend(fontsize=8)
    fig.suptitle("Measured short-window spectra — actual acquisition gaps excluded")
    fig.text(0.5, 0.015, "16-sample Hann windows. These are logger-output spectra, not proof of long-term sensor bias behavior.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 0.94))
    fig.savefig(folder / "noise_spectra.png", dpi=160)
    plt.close(fig)

    # Flat profiles mean tau is unresolved; a fitted point alone is misleading.
    names = estimates.channel.tolist()
    fig, axes = plt.subplots(4, 3, figsize=(15, 13))
    for ax, name in zip(axes.flat, names):
        rows = profiles[(profiles.channel == name) & (profiles.detrended == 1)]
        ax.semilogx(rows.tau_s, rows.delta_nll_from_best, "-", linewidth=1.3)
        ax.axhline(1.920729, color="grey", linestyle="--", label="Approx. profile reference")
        duration = estimates.loc[estimates.channel == name, "duration_s"].iloc[0]
        ax.axvline(duration, color="grey", linestyle=":", label="Actual record duration")
        ax.set(title=name, xlabel="Conditional GM time constant τ (s)", ylabel="Δ negative log likelihood", ylim=(-0.05, 10))
        ax.grid(True, alpha=0.25)
    for ax in list(axes.flat)[len(names):]:
        ax.axis("off")
    axes.flat[0].legend(fontsize=7)
    fig.suptitle("GM likelihood profiles after linear detrending — flat/boundary profiles are not measured time constants")
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(folder / "gm_tau_profiles.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(13, 7), sharex=True)
    for ax, name, unit in zip(axes, ["pressure", "altitude"], ["Pa", "m"]):
        rows = series[(series.channel == name) & (series.detrended == 1)]
        ax.scatter(rows.time_s, rows.measured_value, s=5, alpha=0.5, label="Fresh measured observations")
        ax.plot(rows.time_s, rows.GLS_mean_or_trend, linewidth=1.5, label="Fitted deterministic trend")
        ax.plot(rows.time_s, rows.filtered_colored_model_value, linewidth=0.9, label="Conditional colored-model fit")
        ax.set(title=name, ylabel=unit)
        ax.grid(True, alpha=0.25)
        ax.legend(fontsize=8)
    axes[-1].set_xlabel("Actual recording-relative time (s)")
    fig.suptitle("Barometer fit — atmospheric variation, sensor effects and filtering are not separated")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(folder / "barometer_fit.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
