"""Plot recorded Pi backlog and separately labeled desktop profiling results."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

root = Path(__file__).resolve().parent
health = pd.read_csv(root / "live_stationary_155/live_status.csv")
values = {}
for line in (root / "desktop_replay/desktop_benchmark.txt").read_text().splitlines():
    if "=" in line:
        key, value = line.split("=", 1)
        try:
            values[key] = float(value)
        except ValueError:
            pass

plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .2})
fig, axes = plt.subplots(2, 1, figsize=(11, 8))
fig.suptitle("Run 155: processing backlog and saved-IQ replay", fontsize=15)
axes[0].plot(health.received_time_s, health.processing_lag_s, "o-", color="tab:blue", label="Recorded Pi processing lag")
axes[0].axhline(2, ls="--", color="tab:red", label="Separate 2 s lag limit")
queue = axes[0].twinx()
queue.plot(health.received_time_s, health.queue_blocks, "s-", color="tab:orange", label="Recorded queue depth")
queue.axhline(16, ls=":", color="tab:orange", label="Default queue capacity")
axes[0].set(xlabel="Processed IQ time (s)", ylabel="Completion lag (s)", ylim=(0, 2.1),
            title="Pi logs: backlog grew until acquisition stopped after 5.958 s of saved IQ")
queue.set(ylabel="Queued USB blocks", ylim=(0, 18))
lines = axes[0].get_lines() + queue.get_lines()
axes[0].legend(lines, [line.get_label() for line in lines], fontsize=9, loc="upper left")

labels = ["Packet decoding + IRA seeding", "Frequency estimation + audit", "Channel 3 / navigation delivery"]
durations = [values["packet_stage_seconds"], values["frequency_stage_seconds"], values["navigation_stage_seconds"]]
axes[1].barh(labels, durations, color=["tab:orange", "tab:blue", "tab:green"])
axes[1].invert_yaxis()
axes[1].set(xlabel="Elapsed stage wall time on development desktop (s)", xlim=(0, 3.7),
            title="Desktop replay only: frequency branch accounted for 97.45% of three-stage time")
for i, duration in enumerate(durations):
    axes[1].text(duration + .035, i, f"{duration:.4f} s", va="center")
fig.text(.5, .022, "Original Pi: 16 PASS rows, one ground-position IRA packet, no orbit confirmation and no EKF updates.\n"
         "Desktop timings reproduce the saved RF outputs; they are not measurements of the Pi's CPU or storage performance.",
         ha="center", va="bottom", fontsize=9)
fig.tight_layout(rect=(0, .09, 1, .95))
fig.savefig(root / "run155_diagnostic.png", dpi=160)
plt.close(fig)
