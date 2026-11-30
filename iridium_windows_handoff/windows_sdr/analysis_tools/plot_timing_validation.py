"""Render saved C++ timing audit outputs. No navigation fitting or correction."""
import csv
import json
from pathlib import Path
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root = Path(sys.argv[1]).resolve()
latest = Path(sys.argv[2]).resolve()
output = Path(sys.argv[3]).resolve()
output.mkdir(parents=True, exist_ok=True)
target = output / "delivery_timing_comparison.png"
if target.exists():
    raise SystemExit("Refusing to overwrite a plot")

fig, axes = plt.subplots(2, 1, figsize=(11, 8), constrained_layout=True)
for name, label in [
    ("windows_live_20261124_163416_029709_analysis_20261124_165324", "Earlier 600 s field recording"),
    ("windows_live_20261124_204659_c99af5_analysis_20261124_222409", "Interrupted field recording"),
    ("windows_live_20261124_210647_c046dc_analysis_20261124_222409", "Completed 900 s field recording"),
]:
    with (root / "iridium_pipeline/results" / name / "callback_timeline.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    axes[0].plot([float(r["first_sample_time_s"]) for r in rows],
                 [float(r["delivery_excess_since_first_s"]) for r in rows], label=label)

for recording, label in [
    (root / "iridium_pipeline/results/timing_baseline_20261125_003116", "Before change: 90 s light-reception baseline"),
    (latest, "Updated production launcher: 300 s RF test"),
]:
    with (recording / "callback_clock_audit.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    axes[1].plot([float(r["sample_start_s"]) for r in rows],
                 [1000 * float(r["host_minus_sample_elapsed_s"]) for r in rows], label=label)

axes[0].set(ylabel="Host minus nominal sample elapsed (s)", title="Original field discrepancy; archived UTC unchanged")
axes[1].set(ylabel="Host minus nominal sample elapsed (ms)", title="Today's checks: discrepancy absent before and after change")
for axis in axes:
    axis.set_xlabel("Nominal sample time since recording start (s)")
    axis.grid(alpha=.25)
    axis.legend(fontsize=8)
fig.suptitle("Delivery timing evidence — callbacks are not calibrated ADC timestamps")
fig.savefig(target, dpi=160)
plt.close(fig)
print(target)
