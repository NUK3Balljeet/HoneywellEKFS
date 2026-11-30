"""Plot C++ IRA-seeded Channel 3 decisions; no association or estimation here."""
from pathlib import Path
import argparse
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_folder", type=Path)
    args = parser.parse_args()
    folder = args.result_folder
    plots = folder / "plots"
    plots.mkdir(exist_ok=True)
    points = pd.read_csv(folder / "channel3_measurements.csv")
    seeds = pd.read_csv(folder / "ira_seed_events.csv")
    nominal = 1626000000 + 5 * (500000 / 24)
    accepted = points[points.accepted == 1]
    # This display crop is not a classification/association gate. The C++ stage
    # evaluated every precise measurement, including old ambiguous assignments.
    nearby = points[(points.measured_rf_frequency_hz - nominal).abs() < 100000]
    unassigned = nearby[(nearby.accepted == 0) & (nearby.quality_category == "PASS")]
    review = nearby[nearby.quality_category != "PASS"]
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": .25})
    colors = {}
    note = "IRA-seeded frequency-continuity hypotheses; Channel 3 payload IDs are not decoded; UTC/orbit/measurement uncertainty remains unvalidated"

    def label(decoded_id):
        return f"IRA decoded ID {int(decoded_id)}"

    def save(fig, name):
        fig.savefig(plots / name, dpi=150, bbox_inches="tight")
        plt.close(fig)

    for offset, title, filename in [
        (False, "IRA-initialized Channel 3 received-frequency associations", "channel3_received_frequencies.png"),
        (True, "Channel 3 Doppler measurements with causal IRA identity seeds", "channel3_offsets_by_satellite.png"),
    ]:
        fig, ax = plt.subplots(figsize=(13, 6))
        y = "measured_doppler_hz" if offset else "measured_rf_frequency_hz"
        if len(unassigned):
            ax.scatter(unassigned.time_s, unassigned[y], s=12, color="0.65", alpha=.7, label="PASS, unassigned")
        if len(review):
            ax.scatter(review.time_s, review[y], s=18, marker="x", color="0.45", label="Measurement quality review")
        for decoded_id, group in accepted.groupby("decoded_satellite_id", sort=True):
            confirmed = group[group.radio_confirmed == 1]
            tentative = group[group.radio_confirmed == 0]
            scatter = ax.scatter(confirmed.time_s, confirmed[y], s=16, color=colors.get(decoded_id), label=label(decoded_id))
            if decoded_id not in colors:
                colors[decoded_id] = scatter.get_facecolor()[0]
            if len(tentative):
                ax.scatter(tentative.time_s, tentative[y], s=22, facecolors="none", edgecolors=[colors[decoded_id]])
        for decoded_id, group in seeds[seeds.seed_accepted == 1].groupby("decoded_satellite_id", sort=True):
            values = group.channel3_transferred_offset_hz + (0 if offset else nominal)
            ax.scatter(group.reference_time_s, values, s=45, marker="*", color=colors.get(decoded_id),
                       label=f"{label(decoded_id)}: IRA frequency anchor")
        ax.set(title=title, xlabel="Recording-relative reception time (s)",
               ylabel="Measured offset from nominal Channel 3 (Hz)" if offset else "Received RF frequency (Hz)")
        if len(ax.collections):
            ax.legend(fontsize=8, ncol=2)
        fig.text(.5, -.025, note, ha="center", fontsize=8)
        save(fig, filename)

    fig, ax = plt.subplots(figsize=(13, 5))
    for decoded_id, group in accepted.groupby("decoded_satellite_id", sort=True):
        ax.scatter(group.time_s, group.association_residual_hz / group.association_gate_hz,
                   s=15, color=colors.get(decoded_id), label=label(decoded_id))
    ax.axhline(1, color="0.4", ls="--", lw=.8)
    ax.axhline(-1, color="0.4", ls="--", lw=.8)
    ax.set(title="Channel 3 measured-minus-predicted frequency / engineering association gate",
           xlabel="Recording-relative reception time (s)", ylabel="Association residual / gate")
    if len(accepted):
        ax.legend(fontsize=8)
    fig.text(.5, -.025, "These gates are not calibrated sigma or navigation covariance. IRA offsets are used for association, not subtracted from exported Doppler.", ha="center", fontsize=8)
    save(fig, "channel3_association_residuals.png")

    fig, ax = plt.subplots(figsize=(13, 5))
    for decoded_id, group in accepted.groupby("decoded_satellite_id", sort=True):
        pending = group[group.norad_association_status != "confirmed"]
        confirmed = group[group.norad_association_status == "confirmed"]
        ax.scatter(pending.time_s, pending.track_id, s=25, facecolors="none", edgecolors=[colors[decoded_id]],
                   label=f"{label(decoded_id)}: NORAD pending")
        ax.scatter(confirmed.time_s, confirmed.track_id, s=15, color=colors[decoded_id],
                   label=f"{label(decoded_id)}: NORAD confirmed at that time")
    ax.set(title="Causal Channel 3 track episodes and NORAD confirmation",
           xlabel="Recording-relative reception time (s)", ylabel="Track episode ID")
    if len(accepted):
        ax.legend(fontsize=8, ncol=2)
    fig.text(.5, -.025, "Point IDs are not backfilled from later packets. A long measurement gap requires another IRA seed. All navigation_ready values remain 0.", ha="center", fontsize=8)
    save(fig, "channel3_identity_timeline.png")
    print(f"Saved Channel 3 plots in {plots}")


if __name__ == "__main__":
    main()
