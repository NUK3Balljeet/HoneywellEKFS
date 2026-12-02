"""Replay one decoded recording with the frozen waveform and integrity configuration."""
import argparse
import csv
import json
from pathlib import Path
import sys

from analysis.stationary_filter import FIELDS, replay
from analysis.stationary_pilots import PilotInputs


DECODED_TABLES = (
    "capture.utc_model.json", "capture.blocks.csv", "decoded_ira_review.csv",
    "ira_seed_events.csv", "decoded_ims_review.csv", "all_demodulated_frames.csv",
    "channel3_measurements.csv",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="directory containing the decoded capture")
    parser.add_argument("--orbits", type=Path, required=True, help="CelesTrak-style Iridium OMM CSV for this capture")
    parser.add_argument("--output", type=Path, help="new output CSV (default: fixes.csv in the recording directory)")
    args = parser.parse_args()
    output = args.output or args.recording / "fixes.csv"
    missing = [str(args.recording / name) for name in DECODED_TABLES if not (args.recording / name).is_file()]
    if not args.orbits.is_file():
        missing.append(str(args.orbits))
    if missing:
        parser.error("Missing required input: " + ", ".join(missing))
    if output.exists():
        parser.error(f"Output already exists. Choose a new --output path: {output}")
    try:
        inputs = PilotInputs(args.recording, orbit_file=args.orbits)
        inputs.full_slot_clock = True
        rows, stats = replay(inputs, integrity=True)
        if not len(rows):
            raise ValueError("Recording contains no usable integer-second output tick")
        output.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation protects both the recording and previous results.
        stream = output.open("x", encoding="utf-8", newline="")
        try:
            with stream:
                writer = csv.writer(stream)
                writer.writerow(FIELDS)
                writer.writerows(rows)
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(2, f"Receiver could not complete the replay: {exc}\n")
    if not stats["satellites"]:
        print("No spacecraft measurement reached the estimator. All output rows represent the starting prior.", file=sys.stderr)
    print(json.dumps({"output": str(output), "rows": len(rows), "start_s": inputs.start_s,
                      "satellites": stats["satellites"], "full_slot_anchors": stats["full_slot_count"]}))


if __name__ == "__main__":
    main()
