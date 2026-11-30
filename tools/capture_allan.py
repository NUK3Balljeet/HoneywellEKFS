"""Capture stationary BNO055 data from the HoneywellAllan sketch."""
import argparse
import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import sys
import time

import numpy as np
import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from honeywell_nav.sensor_calibration import allan_deviation

PERIOD_US = 40_000
WRAP_US = 1 << 32
MAX_GAP_US = 1_000_000
MISSING_RATE_DENOMINATOR = 10_000  # Strictly less than 0.01%.
MAX_RELATIVE_JITTER = 0.05
DEFAULT_MIN_SEGMENT_HOURS = 6
MAX_INCONSISTENT_FRAMES = 3
READY = b"READY,ALLAN3"
BOOT = b"BOOT,ALLAN3"
AXES = ("ax", "ay", "az", "gx", "gy", "gz")
LEGACY_HEADER = ("slot", "micros_raw", "elapsed_us", *AXES)
HEADER = (*LEGACY_HEADER, "calib_stat", "bno_temp_c")


def wait_ready(port):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        port.write(b"?")
        line = port.readline().strip()
        if line == READY:
            return
        if line.startswith(b"ERROR,"):
            raise ValueError(line.decode("ascii", errors="replace"))
    raise ValueError("No READY,ALLAN3. Check the port and upload the current HoneywellAllan sketch.")


def crc8(payload):
    crc = 0
    for byte in payload:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0x07 if crc & 0x80 else 0)) & 0xFF
    return crc


def parse_sample(line):
    fields = line.rstrip(b"\r\n").split(b",")
    if (not line.endswith(b"\n") or len(fields) != 13
            or fields[0] != b"IMU" or fields[-1] != b"END"):
        raise ValueError("Malformed IMU frame")
    try:
        slot, stamp, ax, ay, az, gx, gy, gz, calibration, temperature, checksum = map(
            int, fields[1:-1]
        )
    except ValueError:
        raise ValueError("Invalid integer field") from None
    if checksum != crc8(b",".join(fields[:-2])):
        raise ValueError("IMU CRC-8 mismatch")
    counts = (ax, ay, az, gx, gy, gz)
    if not (1 <= slot < WRAP_US and 0 <= stamp < WRAP_US
            and all(-32768 <= count <= 32767 for count in counts)
            and 0 <= calibration <= 255 and -128 <= temperature <= 127):
        raise ValueError("IMU frame values out of range")
    return slot, stamp, counts, calibration, temperature


def record(port, path, seconds):
    error_path = path.with_suffix(".malformed.csv")
    with (path.open("x", newline="", encoding="ascii") as stream,
          error_path.open("x", newline="", encoding="ascii") as error_stream):
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        errors = csv.writer(error_stream)
        errors.writerow(("host_utc", "previous_slot", "reason", "line_bytes"))
        malformed = 0
        inconsistent = 0
        elapsed = previous_slot = previous_stamp = 0
        last_sample = last_flush = last_report = time.monotonic()
        port.write(b"S")
        try:
            while elapsed < seconds * 1e6:
                line = port.readline()
                now = time.monotonic()
                if now - last_sample > 5:
                    raise ValueError("No valid IMU data for 5 seconds")
                if not line or (not previous_slot and not line.startswith(b"IMU,")):
                    continue
                if line.strip() == BOOT:
                    raise ValueError("Arduino restarted during capture")
                try:
                    slot, stamp, counts, calibration, temperature = parse_sample(line)
                    if previous_slot:
                        step = (stamp - previous_stamp) % WRAP_US
                        if (slot <= previous_slot or step == 0
                                or abs(step - (slot - previous_slot) * PERIOD_US) >= PERIOD_US):
                            inconsistent += 1
                            raise ValueError("Arduino timestamp and slot counter disagree")
                except ValueError as exc:
                    malformed += 1
                    errors.writerow((datetime.now(timezone.utc).isoformat(),
                                     previous_slot, str(exc), repr(line)))
                    error_stream.flush()
                    if inconsistent >= MAX_INCONSISTENT_FRAMES:
                        raise ValueError("Three consecutive inconsistent IMU frames; "
                                         "possible Arduino clock or sequence restart") from None
                    continue
                inconsistent = 0
                if previous_slot:
                    elapsed += step
                writer.writerow((slot, stamp, elapsed, *counts, calibration, temperature))
                previous_slot, previous_stamp, last_sample = slot, stamp, now
                if now - last_flush >= 1:
                    stream.flush()
                    last_flush = now
                if now - last_report >= 60:
                    print(f"Recorded {elapsed / 3600e6:.3f} of {seconds / 3600:.3f} h", flush=True)
                    last_report = now
        finally:
            try:
                port.write(b"X")
            except serial.SerialException:
                pass
            print(f"Skipped {malformed:,} malformed serial lines. Log: {error_path.resolve()}")


REPEAT_LAGS = (1, 2, 3)
REPEAT_EXCESS_LIMIT = 0.05
REPEAT_MIN_PAIRS = 1_000
PARITY_NAMES = ("even-slot", "odd-slot")  # Parity of a lag-1 pair's starting slot.


def lag_pairs(slots, lag):
    """Mask of start indices i whose slots i..i+lag are all consecutive (no gap inside)."""
    adjacent = np.diff(np.asarray(slots)) == 1
    if len(adjacent) < lag:
        return np.zeros(0, dtype=bool)
    return np.lib.stride_tricks.sliding_window_view(adjacent, lag).all(axis=1)


def identical_runs(values, adjacent_pairs):
    """Lengths of runs of identical values, split at value changes and slot gaps."""
    breaks = np.flatnonzero(~((values[1:] == values[:-1]) & adjacent_pairs)) + 1
    return np.diff(np.r_[0, breaks, len(values)])


def summarize_duplicates(counts, slots):
    """Exploratory screen: lag-1 repeat excess over a lag-2/3 baseline, per axis.

    Slow drift (for example thermal bias drift over 24 h) widens the whole-run
    histogram, so a sum(p^2) baseline underestimates how often neighbouring
    samples match. Drift changes the value by almost nothing over 1-3 slots, so
    it affects the lag-1, lag-2 and lag-3 repeat rates about equally. A stale
    register read held for one extra poll adds repeats only at lag 1. The
    baseline is therefore the mean of the lag-2 and lag-3 rates.

    Limits: fresh readings that are more correlated at lag 1 than at lags 2-3
    (hardware low-pass filtering) also give lag-1 excess, and holds that span
    three or more polls add lag-2/3 matches too, raising the baseline. Pairs
    are serially dependent and share observations, so the screen has no
    calibrated error rate; the run-length line is a separate descriptive aid.
    """
    valid = {lag: lag_pairs(slots, lag) for lag in REPEAT_LAGS}
    sizes = {lag: int(mask.sum()) for lag, mask in valid.items()}
    print("Lag-1 repeat excess over the lag-2/3 baseline "
          "(gap-free slot runs only; exploratory screen):")
    if not sizes[1]:
        print("  No adjacent slots; repeat rates unavailable.")
        return
    # Group gap-free lag-1 pairs by the parity of their starting slot number, not
    # their CSV row: a missed slot flips row parity relative to slot parity.
    # A pair starting at slot s uses s and s+1 and the next same-parity pair
    # starts at s+2 or later, so pairs within a parity share no samples. The
    # 5 pp effect gate is applied to each parity so repeats concentrated on one
    # parity are not diluted by the other. No significance test is claimed.
    start_slots = np.asarray(slots)[:-1]
    parity_masks = [valid[1] & (start_slots % 2 == parity) for parity in range(2)]
    parity_sizes = [int(mask.sum()) for mask in parity_masks]
    baseline_ok = all(sizes[lag] >= REPEAT_MIN_PAIRS for lag in (2, 3))
    for axis, values in zip(AXES, counts.T):
        matches = {lag: (values[lag:] == values[:-lag]) & valid[lag] for lag in REPEAT_LAGS}
        hits = {lag: int(mask.sum()) for lag, mask in matches.items()}
        rate = hits[1] / sizes[1]
        probabilities = np.bincount(values + 32768) / len(values)
        whole_run = float(probabilities @ probabilities)
        line = (f"  {axis}: lag-1 {hits[1]:,}/{sizes[1]:,} ({rate:.2%}), "
                f"lag-2 {hits[2]:,}/{sizes[2]:,}, lag-3 {hits[3]:,}/{sizes[3]:,}, ")
        whole = (f"; whole-run sum(p^2) {whole_run:.2%} "
                 f"(excess {100 * (rate - whole_run):+.2f} pp, drift-sensitive)")
        baseline_rates = [hits[lag] / sizes[lag] for lag in (2, 3) if sizes[lag]]
        if baseline_rates:
            baseline = float(np.mean(baseline_rates))
            print(line + f"baseline {baseline:.2%}, "
                  f"lag-1 repeat excess {100 * (rate - baseline):+.2f} pp" + whole)
            parity_text = []
            flagged = []
            for name, mask, size in zip(PARITY_NAMES, parity_masks, parity_sizes):
                parity_hits = int((matches[1] & mask).sum())
                parity_rate = parity_hits / size if size else 0.0
                parity_text.append(f"{name} {parity_hits:,}/{size:,} ({parity_rate:.2%}, "
                                   f"excess {100 * (parity_rate - baseline):+.2f} pp)")
                if (baseline_ok and size >= REPEAT_MIN_PAIRS
                        and parity_rate - baseline > REPEAT_EXCESS_LIMIT):
                    flagged.append((name, parity_rate - baseline))
            screened = baseline_ok and any(size >= REPEAT_MIN_PAIRS for size in parity_sizes)
            print("    " + ", ".join(parity_text)
                  + ("" if screened else "; insufficient pairs; no screening"))
            for name, excess in flagged:
                print(f"Warning: {axis} {name} lag-1 repeat excess {100 * excess:+.2f} pp over "
                      "the lag-2/3 baseline (exploratory screen, above 5 pp). Stale register "
                      "reads can cause this, but fresh correlated (filtered) readings can too; "
                      "it is not by itself evidence of stale conversions.", file=sys.stderr)
        else:
            print(line + "baseline unavailable" + whole)
            print("    insufficient pairs; no screening")
        runs = identical_runs(values, valid[1])
        long_fraction = runs[runs >= 3].sum() / len(values)
        note = ""
        if np.all(values == values[0]):
            note = "; no variation: axis is constant, so repeat rates are not informative"
        print(f"    runs: longest {int(runs.max()):,} identical gap-free readings, "
              f"{long_fraction:.2%} of samples in runs of 3+ (held readings or quantization "
              f"of a quiet stationary sensor){note}")


def select_segment(data, min_segment_hours=DEFAULT_MIN_SEGMENT_HOURS):
    if len(data) < 20:
        raise ValueError("At least 20 samples are needed for Allan analysis")
    slots, ticks, elapsed = data[:, :3].T
    strides = np.diff(slots)
    intervals = np.diff(elapsed)
    if (slots[0] < 1 or slots[-1] >= WRAP_US or np.any(strides <= 0)
            or np.any((ticks < 0) | (ticks >= WRAP_US))
            or elapsed[0] != 0 or np.any(intervals <= 0)
            or np.any(intervals != np.diff(ticks) % WRAP_US)
            or np.any(np.abs(intervals - strides * PERIOD_US) >= PERIOD_US)):
        raise ValueError("Invalid slot or timestamp sequence in raw CSV")
    missing = int(slots[-1]) - len(slots)
    max_gap = max(int(intervals.max()), (int(slots[0]) - 1) * PERIOD_US)
    print(f"{len(data):,} samples, {missing:,} missed slots "
          f"({missing / int(slots[-1]):.6%}), largest gap {max_gap / 1e6:.6f} s")
    if missing * MISSING_RATE_DENOMINATOR >= slots[-1] or max_gap > MAX_GAP_US:
        raise ValueError("Capture failed timing limits (missed slots must be under 0.01%, "
                         "and gaps at most 1 s). Raw CSV retained.")
    adjacent = strides == 1
    if not np.any(adjacent):
        raise ValueError("Capture has no consecutive slots")
    median_us = float(np.median(intervals[adjacent]))
    if abs(median_us - PERIOD_US) > MAX_RELATIVE_JITTER * PERIOD_US:
        raise ValueError("Capture median period exceeds the 5% tolerance from 40 ms")
    breaks = (~adjacent) | (np.abs(intervals - median_us) > MAX_RELATIVE_JITTER * median_us)
    edges = np.r_[0, np.flatnonzero(breaks) + 1, len(data)]
    durations = elapsed[edges[1:] - 1] - elapsed[edges[:-1]]
    index = int(np.argmax(durations))
    start, end = int(edges[index]), int(edges[index + 1])
    duration_hours = int(durations[index]) / 3_600_000_000
    if duration_hours < min_segment_hours:
        raise ValueError(f"Capture failed timing check: longest contiguous segment is "
                         f"{duration_hours:.6f} h, below the {min_segment_hours:g} h minimum. "
                         "Raw CSV retained.")
    if end - start < 20:
        raise ValueError("Longest contiguous segment has fewer than 20 samples")
    print(f"Using longest contiguous segment without interpolation: "
          f"slots {slots[start]}–{slots[end - 1]}, {end - start:,} of {len(data):,} samples, "
          f"{(elapsed[end - 1] - elapsed[start]) / 1e6:.3f} s")
    return data[start:end]


def analyze(raw_path, output_path, min_segment_hours=DEFAULT_MIN_SEGMENT_HOURS):
    with raw_path.open(newline="", encoding="ascii") as stream:
        header = tuple(next(csv.reader(stream), ()))
    if header not in (HEADER, LEGACY_HEADER):
        raise ValueError("Unrecognized HoneywellAllan CSV header")
    data = np.loadtxt(raw_path, delimiter=",", skiprows=1, ndmin=2, dtype=np.int64)
    if data.shape[1] != len(header):
        raise ValueError("Raw CSV column count does not match its header")
    if np.any((data[:, 3:9] < -32768) | (data[:, 3:9] > 32767)):
        raise ValueError("IMU counts out of range in raw CSV")
    summarize_duplicates(data[:, 3:9], data[:, 0])
    data = select_segment(data, min_segment_hours)
    times = (data[:, 2] - data[0, 2]) / 1e6
    mode = "AMG" if header == HEADER else "legacy NDOF"
    # Keep at least ten nonoverlapping clusters at the longest averaging time.
    sizes = sorted(set(np.geomspace(1, len(data) // 10, num=45).astype(int).tolist()))
    accel = data[:, 3:6] / 100
    gyro = np.deg2rad(data[:, 6:9] / 16)
    estimates = [
        allan_deviation(values, times, cluster_sizes=sizes,
                        maximum_relative_jitter=MAX_RELATIVE_JITTER,
                        provenance=f"BNO055 {mode} register polls; Arduino observation times")
        for values in (accel, gyro)
    ]
    with output_path.open("x", newline="", encoding="ascii") as stream:
        writer = csv.writer(stream)
        writer.writerow(("tau_s", "overlapping_pairs",
                         *(f"{axis}_adev_m_s2" for axis in AXES[:3]),
                         *(f"{axis}_adev_rad_s" for axis in AXES[3:]),
                         *(f"{axis}_avar_m2_s4" for axis in AXES[:3]),
                         *(f"{axis}_avar_rad2_s2" for axis in AXES[3:])))
        for a, g in zip(*(estimate["points"] for estimate in estimates)):
            deviations = (*a["deviation"], *g["deviation"])
            writer.writerow((a["tau_s"], a["overlapping_pairs"], *deviations,
                             *(value ** 2 for value in deviations)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--port", help="Arduino serial port")
    source.add_argument("--analyze-only", type=Path, metavar="CSV",
                        help="Analyze an existing HoneywellAllan raw CSV without opening serial")
    parser.add_argument("--seconds", type=float, default=86400)
    parser.add_argument("--warmup-seconds", type=float, default=600)
    parser.add_argument("--min-segment-hours", type=float, default=DEFAULT_MIN_SEGMENT_HOURS,
                        help="Minimum analyzed duration in hours (default: 6; use 0 for a smoke test)")
    parser.add_argument("--output", type=Path, default=Path("allan_recordings"))
    args = parser.parse_args(argv)
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be finite and positive")
    if not math.isfinite(args.warmup_seconds) or args.warmup_seconds < 0:
        parser.error("--warmup-seconds must be finite and nonnegative")
    if not math.isfinite(args.min_segment_hours) or args.min_segment_hours < 0:
        parser.error("--min-segment-hours must be finite and nonnegative")
    args.output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    raw_path = args.analyze_only or args.output / f"imu_{stamp}.csv"
    output_name = f"{raw_path.stem}_allan" if args.analyze_only else "allan"
    allan_path = args.output / f"{output_name}_{stamp}.csv"
    try:
        if args.port:
            with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=1) as port:
                wait_ready(port)
                print(f"Keep the IMU fixed. Warming up for {args.warmup_seconds:g} s.", flush=True)
                time.sleep(args.warmup_seconds)
                port.reset_input_buffer()
                print(f"Recording {args.seconds:g} s of IMU data to {raw_path.resolve()}", flush=True)
                record(port, raw_path, args.seconds)
        analyze(raw_path, allan_path, args.min_segment_hours)
        print(f"Allan results written to {allan_path.resolve()}")
        return 0
    except KeyboardInterrupt:
        print("Capture interrupted. Any raw CSV already written was retained.", file=sys.stderr)
        return 130
    except (OSError, ValueError) as exc:
        print(f"Capture or analysis failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
