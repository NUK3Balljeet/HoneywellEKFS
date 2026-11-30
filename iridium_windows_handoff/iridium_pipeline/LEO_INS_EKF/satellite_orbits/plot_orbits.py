"""Plot C++ orbit outputs only. No propagation, association or fitting in Python."""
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
    manifest = pd.read_csv(folder / "run_manifest.csv").set_index("key").value
    states = pd.read_csv(folder / "satellite_trajectories.csv")
    matches = pd.read_csv(folder / "position_matches.csv")
    precise = pd.read_csv(folder / "associated_frequency_measurements.csv")
    packets = pd.read_csv(folder / "associated_decoded_observations.csv")
    associations = pd.read_csv(folder / "id_associations.csv")
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.25})
    note = "Provisional UTC / orbital elements / Earth orientation; receiver location supplied, not estimated"

    def save(fig, name):
        fig.savefig(plots / name, dpi=155, bbox_inches="tight")
        plt.close(fig)

    def satellite_label(norad, name=""):
        ids = associations[associations.norad_id == norad].decoded_satellite_id
        prefix = "Decoded " + ",".join(str(int(v)) for v in ids) + " → " if len(ids) else ""
        return prefix + (name + " / " if name else "") + f"NORAD {int(norad)}"

    fig, ax = plt.subplots(figsize=(12, 5))
    for decoded_id, data in matches[matches.distance_m.notna()].groupby("decoded_satellite_id"):
        ax.scatter(data.time_s, data.distance_m / 1000, s=15, label=f"Decoded ID {decoded_id}")
    # Gate comes from the explicit CLI option or documented C++ default.
    gate = float(manifest.get("max-distance-km", 50))
    ax.axhline(gate, ls="--", color="black", lw=0.8, label=f"Position gate ({gate:g} km)")
    ax.set(title="Decoded spacecraft position versus nearest propagated orbit", xlabel="Recording-relative time (s)", ylabel="3D ECEF separation (km)")
    ax.legend(fontsize=8)
    fig.text(0.5, -0.03, note, ha="center", fontsize=8)
    save(fig, "position_match_distances.png")

    fig, ax = plt.subplots(figsize=(12, 5))
    colors = {}
    for norad, data in states.groupby("norad_id"):
        tentative = data.association_status.iloc[0] == "tentative"
        line, = ax.plot(data.recording_time_s, data.geometric_doppler_hz, ls="--" if tentative else "-", lw=1,
                        label=satellite_label(norad, data.object_name.iloc[0]) + (" (tentative)" if tentative else ""))
        colors[norad] = line.get_color()
    # Only directly decoded, uniquely packet-matched precise measurements receive
    # NORAD labels. No anonymous points inherit an ID from a nearby curve.
    data = precise[precise.norad_id.notna()]
    unmatched = precise[precise.norad_id.isna() & precise.measured_offset_hz.notna()]
    if len(unmatched):
        ax.scatter(unmatched.time_s, unmatched.measured_offset_hz, s=10, color="0.65", alpha=0.65,
                   label="Unassociated phase points (no NORAD assigned)")
    if len(data):
        first = True
        for norad, group in data.groupby("norad_id"):
            ax.scatter(group.time_s, group.measured_offset_hz, s=14, marker="x", color=colors.get(norad),
                       label="Measured phase-frequency offsets (ID matched)" if first else None)
            first = False
    else:
        data = packets[packets.norad_id.notna()]
        if len(data):
            ax.scatter(data.time_s, data.measured_offset_hz, s=14, marker="x", label="Decoder RF offsets (ID matched)")
    if states.empty:
        ax.text(0.5, 0.5, "No orbit passed the association requirements", ha="center", transform=ax.transAxes)
    ax.set(title="Predicted geometric Doppler and received-frequency offsets", xlabel="Recording-relative time (s)", ylabel="Frequency offset from nominal carrier (Hz)")
    if len(ax.lines) or len(ax.collections):
        ax.legend(fontsize=8)
    fig.text(0.5, -0.03, note + "; clock/TX offsets are not removed", ha="center", fontsize=8)
    save(fig, "predicted_and_measured_doppler.png")

    fig, ax = plt.subplots(figsize=(12, 5))
    data = precise[precise.measured_minus_predicted_hz.notna()]
    if len(data):
        for norad, group in data.groupby("norad_id"):
            ax.scatter(group.time_s, group.measured_minus_predicted_hz, s=15, label=satellite_label(norad))
    else:
        for norad, group in packets[packets.measured_minus_predicted_hz.notna()].groupby("norad_id"):
            ax.scatter(group.time_s, group.measured_minus_predicted_hz, s=15, label=f"NORAD {int(norad)} (decoder RF)")
    ax.axhline(0, lw=0.7, color="black")
    ax.set(title="Measured offset minus predicted geometric Doppler", xlabel="Recording-relative time (s)", ylabel="Combined residual (Hz)")
    if len(ax.collections):
        ax.legend(fontsize=8)
    fig.text(0.5, -0.03, "Residual includes receiver/TX frequency errors, timing, orbit errors and measurement noise", ha="center", fontsize=8)
    save(fig, "doppler_residuals.png")

    if not states.empty:
        fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True, constrained_layout=True)
        fig.suptitle("SGP4 satellite trajectories in the Earth-fixed frame")
        for norad, group in states.groupby("norad_id"):
            for axis, component in zip(axes, "xyz"):
                axis.plot(group.recording_time_s, group[f"ecef_{component}_m"] / 1000, lw=1, label=satellite_label(norad, group.object_name.iloc[0]))
                axis.set_ylabel(f"ECEF {component.upper()} (km)")
        axes[-1].set_xlabel("Recording-relative time (s)")
        axes[0].legend(fontsize=8)
        save(fig, "ecef_trajectories.png")

    if (folder / "time_alignment_scan.csv").exists():
        scan = pd.read_csv(folder / "time_alignment_scan.csv").sort_values("candidate_offset_s")
        fig, ax = plt.subplots(figsize=(12, 5))
        ax.plot(scan.candidate_offset_s, scan.mean_of_per_ID_median_distance_m / 1000, lw=1)
        offset = float(manifest["fitted_time_offset_s"])
        ax.axvline(offset, color="black", ls="--", label=f"Position-fitted offset {offset:g} s")
        ax.set(title="Exploratory common time alignment from decoded positions", xlabel="Offset added to nominal recording-start UTC (s)", ylabel="Mean of per-ID median ECEF separations (km)")
        ax.legend()
        fig.text(0.5, -0.03, "This fit can absorb along-track orbit error; it does not independently verify UTC", ha="center", fontsize=8)
        save(fig, "exploratory_time_alignment.png")
    print(f"Saved plots in {plots}")


if __name__ == "__main__":
    main()
