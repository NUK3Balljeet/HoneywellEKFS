"""Plot previously calculated C++ review CSVs for two recordings."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter

parser = argparse.ArgumentParser()
parser.add_argument("first", type=Path)
parser.add_argument("second", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(exist_ok=False)

def read(folder, name):
    with (folder / name).open(newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))

def values(rows, key):
    return [float(row[key]) for row in rows]

plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .22})
fig, axes = plt.subplots(2, 2, figsize=(14, 9), constrained_layout=True)
for folder, label, color in [(args.first, "Interrupted 30-minute request", "#2459a7"), (args.second, "Completed 15-minute run", "#d36c18")]:
    metrics = {row["metric"]: float(row["value"]) for row in read(folder, "metrics.csv")}
    trace = read(folder, "position_trace.csv")
    timeline = read(folder, "callback_timeline.csv")
    axes[0, 0].plot(values(trace[1:], "time_s"), values(trace[1:], "latitude_deg"), color=color, label=label)
    axes[0, 1].plot(values(trace[1:], "time_s"), values(trace[1:], "longitude_deg"), color=color, label=label)
    axes[1, 0].plot(values(trace[1:], "time_s"), values(trace[1:], "horizontal_error_m"), color=color, label=label)
    axes[1, 1].plot(values(timeline, "first_sample_time_s"), values(timeline, "delivery_excess_since_first_s"), color=color, label=label, lw=1)
for ax, ref, seed, ylabel in [
    (axes[0, 0], "reference_latitude_deg", "initial_latitude_deg", "Latitude (degrees N)"),
    (axes[0, 1], "reference_longitude_deg", "initial_longitude_deg", "Longitude (degrees)"),
]:
    ax.axhline(metrics[ref], color="#22804b", ls="--", label="Supplied reference")
    ax.axhline(metrics[seed], color="#777777", ls=":", label="Initial guess")
    ax.set_ylabel(ylabel)
    formatter = ScalarFormatter(useOffset=False)
    formatter.set_scientific(False)
    ax.yaxis.set_major_formatter(formatter)
axes[1, 0].axhline(metrics["initial_position_error"], color="#777777", ls=":", label="Initial error: 852 m")
axes[1, 0].set_ylabel("Horizontal error against reference (m)")
axes[1, 1].set_ylabel("Host delivery minus nominal sample elapsed (s)")
for ax in axes.flat:
    ax.set_xlabel("Nominal sample time in each recording (s)")
    ax.set_xlim(left=0)
    ax.legend(fontsize=8)
fig.suptitle("Evening recordings: different position behavior, persistent sample-timeline discrepancy\nInitial guess is not a measured position; reference is evaluation only", fontsize=12)
fig.savefig(args.output / "recording_comparison.png", dpi=180)
plt.close(fig)
print(args.output / "recording_comparison.png")
