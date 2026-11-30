"""Offline evidence replay v1; does not admit observations to the EKF.

Run: python -B tools/reproduce_previous_team_doppler.py
Dependencies: numpy, scipy, matplotlib. Original inputs are opened read-only.
The MAT replay is explicitly a settings hypothesis, never a calibrated RF result.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
VERSION = "previous-team-evidence-replay/1"


def long_path(path):
    path = str(Path(path).resolve())
    return "\\\\?\\" + path if os.name == "nt" else path


def locate():
    children = list(ROOT.iterdir())
    drive = [p for p in children if p.is_dir() and p.name.startswith("HoneywellPreviousYearTeamGoogleDrive")]
    repo = [p for p in children if p.is_dir() and p.name == "HoneywellPrviousYearGithubRepo"]
    if len(drive) != 1 or len(repo) != 1:
        raise RuntimeError(f"Archive location ambiguous: {drive}, {repo}")
    return drive[0], repo[0]


def inventory(roots):
    rows = []
    def fail(error):
        raise error
    for root in roots:
        for directory, dirs, files in os.walk(long_path(root), onerror=fail):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(directory, name)
                digest = hashlib.sha256()
                with open(full, "rb") as stream:
                    while chunk := stream.read(8 * 1024 * 1024):
                        digest.update(chunk)
                plain = full[4:] if full.startswith("\\\\?\\") else full
                rows.append(dict(archive=root.name, path=str(Path(plain).relative_to(ROOT)),
                                 size=os.stat(full).st_size, sha256=digest.hexdigest(),
                                 extension=Path(name).suffix.lower()))
    return rows


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replay(output, drive, repo):
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.io import loadmat, whosmat

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repo / "Python_Parsing"))
    legacy = load_module(repo / "Python_Parsing/doppler.py", "previous_doppler")
    result = dict(version=VERSION, status="partial; no measured-versus-predicted reproduction",
                  ekf_admitted_observations=0, network_used=False)
    logs = {}
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), constrained_layout=True)
    for ax, name in zip(axes, ("dopplershifts", "dopplershiftsnew")):
        path = repo / "Python_Parsing" / name
        data = np.loadtxt(path, skiprows=1, ndmin=2)
        with (output / (name + ".csv")).open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["channel_index", "legacy_nominal_minus_received_hz", "coarse_complex_sample_index", "file_offset"])
            writer.writerows(data)
        logs[name] = dict(rows=len(data), channels=sorted(set(data[:, 0].astype(int).tolist())),
                          offset_groups=sorted(set(data[:, 3].astype(int).tolist())),
                          min_hz=float(data[:, 1].min()), max_hz=float(data[:, 1].max()),
                          utc=None, norad=None, calibrated_doppler=False)
        for channel in sorted(set(data[:, 0])):
            subset = data[data[:, 0] == channel]
            ax.scatter(subset[:, 2], subset[:, 1], s=9, label=f"channel {channel:g}")
        ax.set(title=f"{name}: unassociated archived offsets", xlabel="Local complex sample index (NOT UTC)",
               ylabel="Nominal minus received [Hz]")
        ax.legend(fontsize=7, ncol=4)
        ax.grid(alpha=.2)
    fig.savefig(output / "archived_channel_offsets.png", dpi=150)
    plt.close(fig)
    result["logs"] = logs

    mat = drive / "Subsystems/RawBreakup1_1.mat"
    workspace = loadmat(long_path(mat))
    signal = workspace["complex_signal"].ravel()
    # Follow actual legacy N, hop, Fs and center settings, but association to
    # this different MAT input is UNKNOWN. Bound replay to the first 1M samples.
    count = min(1_000_000, len(signal))
    peaks = legacy.stft_peaks(signal[:count], 200_000, 100_000, 3_200_000, 0)
    shifts = legacy.duplex_comparisions(peaks, 1_622_000_000)
    processed = legacy.process_doppler_shifts(shifts, 200_000, 0, 3_200_000, [], 0)
    with (output / "mat_hypothesis_candidates.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["channel_index", "legacy_nominal_minus_received_hz", "coarse_sample_index", "file_offset"])
        writer.writerows(processed)
    result["mat_hypothesis"] = dict(variables=whosmat(long_path(mat)), samples=len(signal),
        replayed_samples=count, sample_rate_hypothesis_hz=3_200_000, center_hypothesis_hz=1_622_000_000,
        peak_count=len(peaks), candidate_count=len(shifts), grouped_rows=len(processed),
        warning="Actual original functions, bounded MAT input, unverified settings; NOT original recording replay or Doppler verification")
    # A single physical peak can be offered to two nominal channels. Preserve
    # the algorithm's actual behavior; this is a unit diagnostic, not RF data.
    midpoint = legacy.IridiumChannels().channels["channel139"] - 1_622_000_000
    candidates = legacy.duplex_comparisions([(40, midpoint, 100_000, 0)], 1_622_000_000)
    result["channel_ambiguity_diagnostic"] = [list(row) for row in candidates]
    # Reproduce the separate hardcoded propagation example without invoking
    # download scripts, modifying paths in originals, or enabling IERS downloads.
    from datetime import datetime, timezone
    from astropy.utils import iers
    iers.conf.auto_download = False
    satellite_module = load_module(repo / "projProp/srcProp/Satellite.py", "previous_satellite")
    tle_json = repo / "projProp/srcProp/TLEfile-2/IridiumTLE-2.json"
    satellite = satellite_module.Satellite(tle_json, "ID_42956")
    epoch = datetime(2026, 3, 10, 8, 23, tzinfo=timezone.utc)
    _, *rv = satellite.satPropagateSetTime(epoch)
    position, velocity = np.array(rv[:3]), np.array(rv[3:])
    receiver = np.array([-2196.132, -4739.898, 3434.375])
    distance, legacy_hz = satellite_module.Satellite.estimatedDoppler(position, velocity, receiver, [0, 0, 0], 1.62e9)
    los = (position - receiver) / np.linalg.norm(position - receiver)
    signed_hz = -1.62e9 * float(los @ (velocity * 1000)) / 299792458
    result["separate_original_prediction_example"] = dict(norad=42956, name="IRIDIUM 100",
        utc=epoch.isoformat(), receiver_ecef_km=receiver.tolist(), position_ecef_km=position.tolist(),
        velocity_ecef_kmps=velocity.tolist(), carrier_hypothesis_hz=1.62e9,
        legacy_unsigned_unit_mismatched_hz=float(legacy_hz), corrected_signed_geometry_hz=signed_hz,
        frame_policy="Astropy bundled IERS, auto_download=False; diagnostic only, not archived capture EOP",
        measured_observations=0, rms_hz=None)
    result["orbit_snapshots"] = []
    for path in sorted((repo / "projProp/srcProp").rglob("*.json")):
        data = json.loads(path.read_text())
        epochs = sorted({entry["EPOCH"] for entries in data.values() for entry in entries})
        result["orbit_snapshots"].append(dict(path=str(path.relative_to(ROOT)), count=len(data),
            first_epoch=epochs[0], last_epoch=epochs[-1], norad_43931=data.get("ID_43931")))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/previous_team_audit/replay_v2")
    args = parser.parse_args()
    roots = locate()
    # Refuse outputs inside either original archive.
    output = args.output.resolve()
    if any(output == r or r in output.parents for r in roots):
        raise ValueError("Output must be outside the original archives")
    output.mkdir(parents=True, exist_ok=False)
    before = inventory(roots)
    result = replay(output, *roots)
    after = inventory(roots)
    if before != after:
        raise RuntimeError("Archive contents changed during replay")
    result["originals_verified_unchanged"] = True
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (output / "inventory.json").write_text(json.dumps(dict(files=before, errors=[]), indent=2))
    hashes = collections.defaultdict(list)
    for row in before:
        hashes[row["sha256"]].append(row["path"])
    cross = {h: paths for h, paths in hashes.items() if len({p.split(os.sep)[0] for p in paths}) > 1}
    (output / "cross_archive_duplicates.json").write_text(json.dumps(cross, indent=2))
    print(json.dumps({k: result[k] for k in ("version", "status", "ekf_admitted_observations", "originals_verified_unchanged")}, indent=2))


if __name__ == "__main__":
    main()
