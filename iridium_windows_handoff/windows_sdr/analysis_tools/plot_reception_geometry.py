"""Presentation only: all reception association, orbit propagation and IQ metrics are C++."""
import csv
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

root = Path(sys.argv[1])
with (root / "geometry.csv").open(newline="") as stream:
    rows = list(csv.DictReader(stream))
with (root / "record_satellites.csv").open(newline="") as stream:
    satellites = list(csv.DictReader(stream))

colors = {"received": "#14835e", "IRA only": "#d18b00", "no identified reception": "#c64b45", "unobserved": "#929aa5"}
fig, axes = plt.subplots(2, 3, figsize=(15, 10), subplot_kw={"projection": "polar"})
for index, ax in enumerate(axes.flat, 1):
    group = [r for r in rows if int(r["window"]) == index]
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_ylim(0, 90)
    ax.set_yticks([0, 30, 60, 75, 90], ["90°", "60°", "30°", "15°", "0°"])
    ax.set_xticks([math.radians(v) for v in range(0, 360, 45)], ["N", "NE", "E", "SE", "S", "SW", "W", "NW"])
    ax.grid(alpha=.35)
    for row in group:
        state = ("unobserved" if row["window_status"] == "not_yet_observed" else
                 "received" if int(row["usable_C3_in_observed_window"]) else
                 "IRA only" if int(row["confirmed_IRA_in_observed_window"]) else "no identified reception")
        angle, radius = math.radians(float(row["mid_azimuth_deg"])), 90 - float(row["mid_elevation_deg"])
        ax.scatter(angle, radius, color=colors[state], s=90, edgecolor="white", zorder=3)
        label = row["name"].replace("IRIDIUM", "I")
        ax.annotate(label, (angle, radius), xytext=(6, 7), textcoords="offset points", fontsize=9)
    first = group[0]
    title = f'{first["window_start_CST"][11:19]}–{first["window_end_CST"][11:19]} CST'
    if first["window_status"] == "not_yet_observed":
        title += "\nRecording ended before this window"
    ax.set_title(title, pad=25, fontsize=10)
fig.suptitle("Predicted three-satellite windows above 15° | November 29, 2026\nMarkers show predicted positions at each window midpoint; colors summarize reception during the whole window", fontsize=13)
fig.legend(handles=[Line2D([], [], marker="o", linestyle="", color=c, label=s) for s, c in colors.items()], loc="lower center", ncol=4)
fig.subplots_adjust(top=.85, bottom=.09, hspace=.45, wspace=.32)
fig.savefig(root / "sky_windows.png", dpi=170)
plt.close(fig)

observed = [r for r in rows if r["window_status"] == "complete_window"]
fig, axes = plt.subplots(1, 2, figsize=(14, 6))
for row in satellites:
    state = "received" if int(row["usable_C3_points"]) else "IRA only" if int(row["confirmed_IRA_packets"]) else "no identified reception"
    axes[0].scatter(float(row["inclination_deg"]), int(row["usable_C3_points"]), color=colors[state], s=45)
    if int(row["usable_C3_points"]) >= 40:
        axes[0].annotate(row["name"].replace("IRIDIUM", "I"), (float(row["inclination_deg"]), int(row["usable_C3_points"])), xytext=(3, 4), textcoords="offset points", fontsize=8)
for norad, label, offset in [("43478", "I161 / I162: zero", (-85, 45)), ("43928", "I175: zero", (-70, 95))]:
    row = next(r for r in satellites if r["norad_id"] == norad)
    axes[0].annotate(label, (float(row["inclination_deg"]), int(row["usable_C3_points"])), xytext=offset, textcoords="offset points", arrowprops={"arrowstyle": "-", "color": "gray"}, fontsize=9)
axes[0].set(xlabel="Orbital inclination at TLE epoch (degrees)", ylabel="Assigned Channel 3 points in observed recording", title="Nearly identical inclinations; small subgroup difference")
for row in observed:
    state = "received" if int(row["usable_C3_in_observed_window"]) else "IRA only" if int(row["confirmed_IRA_in_observed_window"]) else "no identified reception"
    axes[1].scatter(float(row["peak_elevation_deg"]), int(row["usable_C3_in_observed_window"]), color=colors[state], s=45)
    if int(row["usable_C3_in_observed_window"]) > 0:
        axes[1].annotate(f'W{row["window"]} {row["name"].replace("IRIDIUM", "I")}', (float(row["peak_elevation_deg"]), int(row["usable_C3_in_observed_window"])), xytext=(3, 4), textcoords="offset points", fontsize=8)
for window, norad, offset in [("5", "43928", (-195, 65)), ("3", "43257", (5, 90))]:
    row = next(r for r in observed if r["window"] == window and r["norad_id"] == norad)
    axes[1].annotate(f'W{window} {row["name"].replace("IRIDIUM", "I")}: no identified reception', (float(row["peak_elevation_deg"]), int(row["usable_C3_in_observed_window"])), xytext=offset, textcoords="offset points", arrowprops={"arrowstyle": "-", "color": "gray"}, fontsize=9)
axes[1].set(xlabel="Maximum predicted elevation during overlap window (degrees)", ylabel="Assigned Channel 3 points in that window", title="High elevation did not guarantee identified reception")
for ax in axes:
    ax.grid(alpha=.25)
fig.suptitle("Reception versus orbit inclination and horizon elevation\nSite 44.971789° N, 93.220045° W, 336 m; frozen logs through 22:04:30 CST", fontsize=12)
fig.tight_layout()
fig.savefig(root / "inclination_elevation.png", dpi=170)
plt.close(fig)
