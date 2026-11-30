"""Run the offline Family 1 assessment against the existing workspace."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

from .imu import analyze
from .rf import UNAVAILABLE, replay


DEFAULT_INPUTS = [
    "deliverables/Honeywell_Allan_Variance_Handoff_20261117/data/HoneywellV5_20261117_085344.csv",
    "docs/stage85_v1/inputs/HoneywellV5_20261117_005329.csv",
]


def encode(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def plot_imu(path, result, data):
    import matplotlib.pyplot as plt

    g = result["gyro"]
    a = result["acceleration"]
    held = data["heldout"]
    shown = held[:1250]
    fig, axes = plt.subplots(3, 2, figsize=(12, 9), layout="constrained")
    for axis, raw_ax, residual_ax in zip("xyz", axes[:, 0], axes[:, 1]):
        k = "xyz".index(axis)
        t = (data["t"][shown] - data["t"][shown[0]])
        values = np.rad2deg(data["gyro"][shown, k])
        bias = np.rad2deg(g["mean"][k])
        raw_ax.plot(t, values, label="logged")
        raw_ax.plot(t, values - bias, label="bias subtracted", alpha=.65)
        raw_ax.set(xlabel="Elapsed from first held-out sample (s)", ylabel=f"Gyro {axis} (deg/s)")
        raw_ax.legend()
        means = np.rad2deg(g["block_means"][:, k])
        residual_ax.plot(np.arange(len(means)), means - bias, ".", label="Training block residual")
        residual_ax.axhline(0, color="black", linewidth=.8)
        residual_ax.set(xlabel="Accepted training block index", ylabel="60 s mean residual (deg/s)",
                        title=f"Bias {bias:+.5f} deg/s")
    fig.suptitle("Apparent gyro zero and held-out correction")
    fig.savefig(path / "gyro.png", dpi=135)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(11, 7), layout="constrained")
    time = data["t"][shown] - data["t"][shown[0]]
    axes[0].plot(time, data["accel"][shown], label=list("xyz"))
    axes[0].set(ylabel="m/s²", title="Logged acceleration components")
    axes[0].legend()
    r = data["norm"][shown, 0]
    axes[1].plot(time, r, label="Logged norm − standard gravity")
    axes[1].plot(time, r - a["mean"][0], label="Training scalar offset subtracted")
    axes[1].set(xlabel="Elapsed from first held-out sample (s)", ylabel="m/s²",
                title="Held-out scalar residual")
    axes[1].legend()
    fig.savefig(path / "accelerometer.png", dpi=135)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(11, 7), layout="constrained")
    step = max(1, len(data["t"]) // 12000)
    axes[0].plot(data["t"][::step] / 3600, data["mag"][::step], label=list("xyz"))
    axes[0].set(ylabel="Logged magnetometer (µT)")
    axes[0].legend()
    axes[1].plot(data["t"][::step] / 3600, data["cal_mag"][::step])
    axes[1].set(ylabel="Mag calibration status", xlabel="MCU elapsed (h)", ylim=(-.2, 3.2))
    fig.savefig(path / "magnetometer.png", dpi=135)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(11, 7), layout="constrained")
    axes[0].plot(data["t"][1:] / 3600, data["dt"] * 1000, ",", label="MCU loop stamp")
    axes[0].plot(data["t"][1:] / 3600, np.diff(data["host"]) * 1000, ",", label="PC reception", alpha=.45)
    axes[0].set(ylabel="Interval (ms)", ylim=(0, 300))
    axes[0].legend()
    axes[1].plot(data["t"][::step] / 3600, (data["host"] - data["t"])[::step])
    for event in result["timing"]["events"]:
        if event["host_discontinuity"]:
            axes[1].axvline(data["t"][event["row_index"]] / 3600, linestyle="--", color="tab:red")
    axes[1].set(xlabel="MCU elapsed (h)", ylabel="PC − MCU elapsed (s)", title="Host clock and delivery diagnostic")
    fig.savefig(path / "timing.png", dpi=135)
    plt.close(fig)


def plot_rf(path, series):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(len(series), 2, figsize=(12, 8), layout="constrained")
    for (session, (t, train, obs, geom, before, after)), (left, right) in zip(series.items(), axes):
        left.scatter(t, obs, s=12, label="Observed")
        left.scatter(t, geom, s=12, marker="x", label="Frozen geometric prediction")
        left.set(title=session.replace("_", " "), ylabel="Frequency offset (Hz)")
        left.legend()
        for mask, label in [(train, "training"), (~train, "held out")]:
            right.scatter(t[mask], before[mask], s=14, label=f"Geometry only · {label}")
            right.scatter(t[mask], after[mask], s=14, marker="x", label=f"With nuisance · {label}")
        right.set(ylabel="Residual (Hz)", yscale="symlog", xlabel="Nominal sample elapsed (s)")
        left.set(xlabel="Nominal sample elapsed (s)")
        right.legend(fontsize=8)
    fig.savefig(path / "october_frequency.png", dpi=135)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--imu", type=Path, action="append", help="V5 CSV (repeatable, defaults to November 17 recordings)")
    parser.add_argument("--output", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    import matplotlib
    matplotlib.use("Agg")

    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    paths = args.imu or [args.root / name for name in DEFAULT_INPUTS]
    for i, path in enumerate(paths, 1):
        record, data = analyze(path)
        plot_path = args.output / f"{i}_{path.stem}"
        plot_path.mkdir()
        plot_imu(plot_path, record, data)
        records.append(record)
    rf, series = replay(args.root)
    plot_rf(args.output, series)
    result = dict(schema_version=1, imu=records, october_rf=rf,
                  unidentifiable={name: dict(estimate=None, covariance=None, required_reference=why)
                                  for name, why in UNAVAILABLE.items()},
                  cross_recording_gyro_check=[
                      dict(source=other["path"], target=target["path"],
                           raw_holdout_mean_radps=target["gyro"]["holdout_raw_mean"],
                           corrected_holdout_mean_radps=target["gyro"]["holdout_raw_mean"] - other["gyro"]["mean"],
                           validation="separate recording, conditional sensor-axis transfer diagnostic")
                      for other in records for target in records if other is not target],
                  production_admitted=False,
                  runtime=dict(python=sys.version, numpy=np.__version__, matplotlib=matplotlib.__version__))
    output = args.output / "results.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2, default=encode)
        stream.write("\n")
    print(output)


if __name__ == "__main__":
    main()
