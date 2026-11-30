import csv
import hashlib
import re

import numpy as np
import pytest

from tools import capture_allan as capture


class FakePort:
    def __init__(self, lines):
        self.lines = iter(lines)
        self.commands = []

    def write(self, command):
        self.commands.append(command)

    def readline(self):
        return next(self.lines)


def frame(slot, tick, temperature=-4, ax=1):
    payload = f"IMU,{slot},{tick},{ax},-2,3,4,5,-6,227,{temperature}".encode()
    return payload + f",{capture.crc8(payload)},END\r\n".encode()


def read_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_startup_ignores_late_ready_and_other_non_imu_lines(tmp_path):
    ready = capture.READY + b"\r\n"
    port = FakePort([ready, ready, b"extra startup message\r\n",
                     frame(1, 2000), frame(2, 42_000)])
    capture.wait_ready(port)
    path = tmp_path / "raw.csv"
    capture.record(port, path, 0.04)

    assert port.commands == [b"?", b"S", b"X"]
    rows = read_rows(path)
    assert [row["slot"] for row in rows] == ["1", "2"]
    assert rows[0]["calib_stat"] == "227"
    assert rows[0]["bno_temp_c"] == "-4"
    assert read_rows(path.with_suffix(".malformed.csv")) == []


def test_record_logs_malformed_lines_and_keeps_valid_samples(tmp_path, capsys):
    malformed = [b"IMU,bad\xff\r\n", frame(2, 42_000, temperature=999),
                 frame(2, 42_000).rstrip(), b"unexpected line\r\n"]
    port = FakePort([frame(1, 2000), *malformed, frame(3, 82_000)])
    path = tmp_path / "raw.csv"
    capture.record(port, path, 0.08)

    assert [row["slot"] for row in read_rows(path)] == ["1", "3"]
    events = read_rows(path.with_suffix(".malformed.csv"))
    assert [event["line_bytes"] for event in events] == [repr(line) for line in malformed]
    assert all(event["previous_slot"] == "1" for event in events)
    assert "Skipped 4 malformed" in capsys.readouterr().out


def test_crc8_known_vector_and_corrupted_frame(tmp_path):
    assert capture.crc8(b"123456789") == 0xF4
    intact = frame(2, 42_000)
    for bad in (intact.replace(b",42000,", b",42001,"), intact.replace(b",-2,", b",-3,")):
        with pytest.raises(ValueError, match="CRC-8 mismatch"):
            capture.parse_sample(bad)
    bad = intact.replace(b",42000,", b",42001,")
    raw = tmp_path / "crc.csv"
    capture.record(FakePort([frame(1, 2000), bad, frame(3, 82_000)]), raw, 0.08)
    assert [row["slot"] for row in read_rows(raw)] == ["1", "3"]
    event, = read_rows(raw.with_suffix(".malformed.csv"))
    assert event["reason"] == "IMU CRC-8 mismatch"


def test_record_unwraps_micros_rollover(tmp_path):
    ticks = [capture.WRAP_US - 20_000, 20_000, 60_000]
    port = FakePort([frame(slot, tick) for slot, tick in enumerate(ticks, 1)])
    path = tmp_path / "raw.csv"
    capture.record(port, path, 0.08)
    rows = read_rows(path)
    assert [int(row["micros_raw"]) for row in rows] == ticks
    assert [int(row["elapsed_us"]) for row in rows] == [0, 40_000, 80_000]


def timing_data(slots):
    elapsed = (slots - slots[0]) * capture.PERIOD_US
    ticks = (elapsed + capture.WRAP_US - capture.PERIOD_US) % capture.WRAP_US
    return np.column_stack((slots, ticks, elapsed))


def test_missed_slot_below_limit_chooses_longest_segment(capsys):
    slots = np.delete(np.arange(1, 20_001), 5000)
    segment = capture.select_segment(timing_data(slots), min_segment_hours=0)
    np.testing.assert_array_equal(segment[:, 0], np.arange(5002, 20_001))
    assert "without interpolation: slots 5002" in capsys.readouterr().out


def test_irregular_consecutive_interval_splits_segment():
    data = timing_data(np.arange(1, 201))
    # Shift both clocks by 3 ms for all samples after slot 50.
    data[50:, 1:] += 3000
    segment = capture.select_segment(data, min_segment_hours=0)
    np.testing.assert_array_equal(segment[:, 0], np.arange(51, 201))


@pytest.mark.parametrize(("last_slot", "first_missing", "missing"), [
    (10_000, 2, 1),           # Exactly 0.01%.
    (10_000, 1, 1),           # Leading loss is also included.
    (10_000, 2, 2),           # Above 0.01%.
    (300_000, 150_000, 25),   # 1.04 s, despite fewer than 0.01% missing.
])
def test_missed_slot_or_gap_limit_rejects(last_slot, first_missing, missing):
    slots = np.r_[np.arange(1, first_missing), np.arange(first_missing + missing, last_slot + 1)]
    with pytest.raises(ValueError, match="failed timing limits"):
        capture.select_segment(timing_data(slots), min_segment_hours=0)


def test_one_second_gap_is_inclusive():
    slots = np.r_[np.arange(1, 10_001), np.arange(10_025, 300_001)]
    segment = capture.select_segment(timing_data(slots), min_segment_hours=0)
    assert segment[0, 0] == 10_025


@pytest.mark.parametrize("header", [capture.HEADER, capture.LEGACY_HEADER])
def test_analyze_only_white_noise_and_random_walk(tmp_path, monkeypatch, header):
    def unexpected_serial(*args, **kwargs):
        pytest.fail("Analyze-only opened serial")

    monkeypatch.setattr(capture.serial, "Serial", unexpected_serial)
    samples = 65_536
    rng = np.random.default_rng(606)
    white = np.rint(rng.normal(0, 100, samples)).astype(int)
    walk = np.rint(np.cumsum(rng.normal(0, 20, samples))).astype(int)
    data = np.zeros((samples, len(header)), dtype=np.int64)
    data[:, :3] = timing_data(np.arange(1, samples + 1))
    data[:, 3] = white  # accel X, counts per m/s^2
    data[:, 6] = walk   # gyro X, counts per degree/s
    raw = tmp_path / "synthetic.csv"
    np.savetxt(raw, data, delimiter=",", fmt="%d", header=",".join(header), comments="")
    checksum = hashlib.sha256(raw.read_bytes()).digest()

    assert capture.main(["--analyze-only", str(raw), "--output", str(tmp_path), "--min-segment-hours", "0"]) == 0
    assert hashlib.sha256(raw.read_bytes()).digest() == checksum
    output, = tmp_path.glob("synthetic_allan_*.csv")
    result = np.genfromtxt(output, delimiter=",", names=True)
    tau = result["tau_s"]
    m = np.rint(tau / 0.04).astype(int)
    band = (m >= 8) & (m <= 128)
    assert band.sum() >= 5
    accel = result["ax_adev_m_s2"][band]
    gyro = result["gx_adev_rad_s"][band]
    assert np.polyfit(np.log(tau[band]), np.log(accel), 1)[0] == pytest.approx(-0.5, abs=0.06)
    assert np.polyfit(np.log(tau[band]), np.log(gyro), 1)[0] == pytest.approx(0.5, abs=0.06)
    np.testing.assert_allclose(accel, 1 / np.sqrt(m[band]), rtol=0.10)
    expected_walk = np.deg2rad(20 / 16) * np.sqrt((2 * m[band] ** 2 + 1) / (6 * m[band]))
    np.testing.assert_allclose(gyro, expected_walk, rtol=0.10)
    np.testing.assert_array_equal(result["overlapping_pairs"], samples - 2 * m + 1)
    np.testing.assert_allclose(result["gx_avar_rad2_s2"], result["gx_adev_rad_s"] ** 2)


def test_watchdog_during_stream_of_bad_frames(tmp_path, monkeypatch):
    clock = iter([0, 0, 1, 2, 3, 4, 5.01])
    monkeypatch.setattr(capture.time, "monotonic", lambda: next(clock))
    port = FakePort([frame(1, 2000), *([b"IMU,bad\n"] * 5)])
    raw = tmp_path / "watchdog.csv"
    with pytest.raises(ValueError, match="No valid IMU data for 5 seconds"):
        capture.record(port, raw, 1)
    assert len(read_rows(raw)) == 1
    assert len(read_rows(raw.with_suffix(".malformed.csv"))) == 4
    assert port.commands[-1] == b"X"


@pytest.mark.parametrize("bad", [frame(20, 42_000), frame(2, 442_000), frame(1, 42_000)])
def test_isolated_consistency_error_is_skipped(tmp_path, bad):
    port = FakePort([frame(1, 2000), bad, frame(3, 82_000)])
    raw = tmp_path / "isolated.csv"
    capture.record(port, raw, 0.08)
    assert [row["slot"] for row in read_rows(raw)] == ["1", "3"]
    events = read_rows(raw.with_suffix(".malformed.csv"))
    assert [event["line_bytes"] for event in events] == [repr(bad)]


def test_persistent_inconsistency_aborts(tmp_path):
    port = FakePort([frame(1, 2000), *(frame(i, 0) for i in range(2, 5))])
    raw = tmp_path / "persistent.csv"
    with pytest.raises(ValueError, match="Three consecutive inconsistent"):
        capture.record(port, raw, 1)
    assert len(read_rows(raw)) == 1
    assert len(read_rows(raw.with_suffix(".malformed.csv"))) == 3
    assert port.commands[-1] == b"X"


@pytest.mark.parametrize(("reset_lines", "message"), [
    ([capture.BOOT + b"\r\n"], "Arduino restarted"),
    ([frame(1, 1000), frame(2, 41_000), frame(3, 81_000)], "sequence restart"),
])
def test_sequence_restart_preserves_original_epoch(tmp_path, reset_lines, message):
    port = FakePort([frame(500, 20_000_000), *reset_lines])
    raw = tmp_path / "restart.csv"
    with pytest.raises(ValueError, match=message):
        capture.record(port, raw, 1)
    assert [row["slot"] for row in read_rows(raw)] == ["500"]


def test_default_minimum_segment_rejects_short_csv(tmp_path, capsys):
    raw = tmp_path / "short.csv"
    data = np.zeros((3001, len(capture.HEADER)), dtype=np.int64)
    data[:, :3] = timing_data(np.arange(1, 3002))
    np.savetxt(raw, data, delimiter=",", fmt="%d", header=",".join(capture.HEADER), comments="")
    assert capture.main(["--analyze-only", str(raw), "--output", str(tmp_path)]) == 1
    assert "longest contiguous segment is 0.033333 h, below the 6 h minimum" in capsys.readouterr().err
    assert raw.exists()
    assert not list(tmp_path.glob("*_allan_*.csv"))


REPEAT_LINE = re.compile(
    r"(\w+): lag-1 [\d,]+/[\d,]+ \([\d.]+%\), lag-2 [\d,]+/[\d,]+, lag-3 [\d,]+/[\d,]+, "
    r"baseline [\d.]+%, lag-1 repeat excess ([+-][\d.]+) pp; "
    r"whole-run sum\(p\^2\) [\d.]+% \(excess ([+-][\d.]+) pp")


def repeat_excesses(text):
    """Map axis -> (lag-based excess pp, whole-run sum(p^2) excess pp)."""
    return {axis: (float(lagged), float(whole))
            for axis, lagged, whole in REPEAT_LINE.findall(text)}


def test_duplicate_summary_counts_axes_independently_and_excludes_gaps(capsys):
    counts = np.tile(np.arange(22)[:, None], (1, 6))
    counts[1:3, 0] = 0  # Two equal lag-1 pairs out of 20, one lag-2 pair.
    counts[3, 1] = counts[2, 1]  # Exactly 5 pp over a zero baseline, no warning.
    counts[11] = counts[10]  # Spans the slot gap, so it is not a pair.
    counts[20:22, 5] = counts[19, 5]
    slots = np.arange(1, 23)
    slots[11:] += 1  # One missed slot between indices 10 and 11.
    capture.summarize_duplicates(counts, slots)
    summary = capsys.readouterr()
    assert ("ax: lag-1 2/20 (10.00%), lag-2 1/18, lag-3 0/16, baseline 2.78%, "
            "lag-1 repeat excess +7.22 pp; whole-run sum(p^2) 6.20% (excess +3.80 pp"
            in summary.out)
    assert ("ay: lag-1 1/20 (5.00%), lag-2 0/18, lag-3 0/16, baseline 0.00%, "
            "lag-1 repeat excess +5.00 pp" in summary.out)
    assert "even-slot 1/10 (10.00%, excess +7.22 pp), odd-slot 1/10" in summary.out
    assert summary.out.count("insufficient pairs; no screening") == 6
    assert "gz: lag-1 2/20 (10.00%), lag-2 1/18, lag-3 0/16, baseline 2.78%" in summary.out
    assert all(f"{axis}: lag-1 0/20 (0.00%), lag-2 0/18, lag-3 0/16" in summary.out
               for axis in ("az", "gx", "gy"))
    assert not summary.err


@pytest.mark.parametrize("stale", [False, True])
def test_repeat_excess_on_quantized_noise(capsys, stale):
    rng = np.random.default_rng(187)
    counts = np.rint(rng.normal(0, 0.8, (20_000, 6))).astype(np.int64)
    if stale:
        counts[1::2, 0] = counts[::2, 0]
    capture.summarize_duplicates(counts, np.arange(1, len(counts) + 1))
    summary = capsys.readouterr()
    assert set(repeat_excesses(summary.out)) == set(capture.AXES)
    assert ("Warning: ax" in summary.err) == stale
    assert summary.err.count("Warning:") == int(stale)


def drifting_counts(samples=20_000, seed=909):
    """Quantized white noise (sigma 0.8 counts) on a slow ~10-count drift."""
    rng = np.random.default_rng(seed)
    phase = np.linspace(0, 1, samples)
    drift = np.column_stack([10 * phase, 5 * np.sin(2 * np.pi * phase),
                             -10 * phase, 5 * np.cos(np.pi * phase),
                             10 * phase ** 2, 5 * np.sin(4 * np.pi * phase)])
    return np.rint(rng.normal(0, 0.8, (samples, 6)) + drift).astype(np.int64)


def test_slow_drift_does_not_trigger_repeat_warning(capsys):
    counts = drifting_counts()
    capture.summarize_duplicates(counts, np.arange(1, len(counts) + 1))
    summary = capsys.readouterr()
    excesses = repeat_excesses(summary.out)
    assert set(excesses) == set(capture.AXES)
    for lagged, whole_run in excesses.values():
        assert abs(lagged) < 2
        assert whole_run > 5  # The old histogram baseline would flag drift.
    assert not summary.err


def test_slow_drift_with_stale_axis_warns_for_that_axis_only(capsys):
    counts = drifting_counts()
    counts[1::2, 0] = counts[::2, 0]
    capture.summarize_duplicates(counts, np.arange(1, len(counts) + 1))
    summary = capsys.readouterr()
    excesses = repeat_excesses(summary.out)
    assert excesses["ax"][0] > 25
    assert all(abs(excesses[axis][0]) < 2 for axis in capture.AXES[1:])
    assert summary.err.count("Warning:") == 1
    # Row 0 is slot 1, so pairs starting on even rows start on odd slots.
    assert "Warning: ax odd-slot lag-1 repeat excess" in summary.err


@pytest.mark.parametrize(("offset", "parity"), [(0, "odd-slot"), (1, "even-slot")])
def test_stale_reads_on_either_parity_warn(capsys, offset, parity):
    counts = drifting_counts()
    counts[offset + 1::2, 3] = counts[offset:-1:2, 3]
    capture.summarize_duplicates(counts, np.arange(1, len(counts) + 1))
    err = capsys.readouterr().err
    assert err.count("Warning:") == 1
    assert f"Warning: gx {parity} lag-1" in err


def test_parity_follows_slot_number_across_a_missed_slot(capsys):
    # Slot 2002 is missing, so CSV row parity flips relative to slot parity
    # halfway through. Stale repeats on even starting slots must stay together.
    slots = np.r_[np.arange(1, 2_002), np.arange(2_003, 4_006)]
    values = 10 * np.arange(len(slots))
    adjacent = np.diff(slots) == 1
    starts = np.flatnonzero(adjacent & (slots[:-1] % 2 == 0))
    stale = starts[::12]
    values[stale + 1] = values[stale]
    counts = np.tile(values[:, None], (1, 6))
    counts[:, 1:] = 10 * np.arange(len(slots))[:, None]
    capture.summarize_duplicates(counts, slots)
    summary = capsys.readouterr()
    assert "ax: lag-1 167/4,002 (4.17%)" in summary.out
    assert "even-slot 167/2,001 (8.35%, excess +8.35 pp), odd-slot 0/2,001" in summary.out
    assert summary.err.count("Warning:") == 1
    assert "Warning: ax even-slot lag-1 repeat excess +8.35 pp" in summary.err


def ar1_counts(samples, rho, sigma, seed):
    rng = np.random.default_rng(seed)
    innovations = rng.normal(0, sigma * np.sqrt(1 - rho ** 2), samples)
    values = np.empty(samples)
    values[0] = rng.normal(0, sigma)
    for i in range(1, samples):
        values[i] = rho * values[i - 1] + innovations[i]
    return np.rint(values).astype(np.int64)


def test_fresh_correlated_readings_warning_is_not_called_stale(capsys):
    # Fresh AR(1) samples (no holds) still repeat more at lag 1 than at lags 2-3.
    counts = np.tile(ar1_counts(100_000, 0.40, 0.8, 4040)[:, None], (1, 6))
    capture.summarize_duplicates(counts, np.arange(1, len(counts) + 1))
    summary = capsys.readouterr()
    assert "lag-1 repeat excess" in summary.out
    warnings = [line for line in summary.err.splitlines() if line.startswith("Warning:")]
    assert warnings  # Seeded: excess is about +6.5 pp on both parities.
    for line in warnings:
        assert "fresh correlated (filtered) readings can too" in line
        assert "not by itself evidence of stale conversions" in line
        assert "exploratory screen" in line


def test_small_sample_with_zero_baseline_is_not_screened(capsys):
    values = np.arange(21)
    values[1] = values[0]
    values[5] = values[4]  # 2/20 lag-1 hits, no lag-2/3 hits.
    capture.summarize_duplicates(np.tile(values[:, None], (1, 6)), np.arange(1, 22))
    summary = capsys.readouterr()
    assert "ax: lag-1 2/20 (10.00%), lag-2 0/19, lag-3 0/18, baseline 0.00%" in summary.out
    assert summary.out.count("insufficient pairs; no screening") == 6
    assert not summary.err


def test_constant_axis_reports_no_variation_and_run_length(capsys):
    counts = np.zeros((1_000, 6), dtype=np.int64)
    counts[:, 1:] = np.arange(1_000)[:, None]
    capture.summarize_duplicates(counts, np.arange(1, 1_001))
    out = capsys.readouterr().out
    assert ("runs: longest 1,000 identical gap-free readings, 100.00% of samples in runs "
            "of 3+" in out)
    assert out.count("no variation: axis is constant") == 1
    assert "quantization of a quiet stationary sensor" in out
    assert out.count("runs: longest 1 identical gap-free readings, 0.00%") == 5


def test_run_lengths_split_at_slot_gaps():
    values = np.array([5, 5, 5, 5, 5, 5])
    adjacent = capture.lag_pairs(np.array([1, 2, 3, 5, 6, 7]), 1)
    np.testing.assert_array_equal(capture.identical_runs(values, adjacent), [3, 3])


def test_sparse_repeats_on_one_parity_warn_and_name_it(capsys):
    # Overall lag-1 excess is 4 pp (below the gate) but the even-slot set is 8 pp.
    # 2,002 rows so each parity has at least REPEAT_MIN_PAIRS pairs.
    values = 10 * np.arange(2_002)
    starts = np.arange(1, 161, 2)  # Rows 1, 3, ... are slots 2, 4, ...: 80 repeats.
    values[starts + 1] = values[starts]
    counts = np.tile(values[:, None], (1, 6))
    counts[:, 1:] = 10 * np.arange(2_002)[:, None]
    capture.summarize_duplicates(counts, np.arange(1, 2_003))
    summary = capsys.readouterr()
    assert "ax: lag-1 80/2,001 (4.00%)" in summary.out
    assert "lag-1 repeat excess +4.00 pp" in summary.out
    assert "even-slot 80/1,000 (8.00%, excess +8.00 pp)" in summary.out
    assert summary.err.count("Warning:") == 1
    assert "Warning: ax even-slot lag-1 repeat excess +8.00 pp" in summary.err


def test_repeat_pairs_spanning_a_gap_are_excluded_at_every_lag(capsys):
    slots = np.array([1, 2, 3, 4, 6, 7, 8, 9, 10])  # Slot 5 missing.
    np.testing.assert_array_equal(capture.lag_pairs(slots, 1), [1, 1, 1, 0, 1, 1, 1, 1])
    np.testing.assert_array_equal(capture.lag_pairs(slots, 2), [1, 1, 0, 0, 1, 1, 1])
    np.testing.assert_array_equal(capture.lag_pairs(slots, 3), [1, 0, 0, 0, 1, 1])
    counts = np.tile(10 * np.arange(len(slots))[:, None], (1, 6))
    counts[4, 0] = counts[3, 0]  # Lag 1 across the gap.
    counts[4, 1] = counts[2, 1]  # Lag 2 across the gap.
    counts[5, 2] = counts[2, 2]  # Lag 3 across the gap.
    counts[1, 3] = counts[0, 3]  # Gap-free lag-1, lag-2 and lag-3 matches.
    counts[6, 3] = counts[4, 3]
    counts[8, 3] = counts[5, 3]
    capture.summarize_duplicates(counts, slots)
    out = capsys.readouterr().out
    for axis in ("ax", "ay", "az", "gy", "gz"):
        assert f"{axis}: lag-1 0/7 (0.00%), lag-2 0/5, lag-3 0/3, baseline 0.00%" in out
    assert "gx: lag-1 1/7 (14.29%), lag-2 1/5, lag-3 1/3, baseline 26.67%" in out


def test_repeat_summary_without_lag_two_or_three_pairs(capsys):
    capture.summarize_duplicates(np.zeros((4, 6), dtype=np.int64), np.array([1, 2, 4, 5]))
    summary = capsys.readouterr()
    assert "ax: lag-1 2/2 (100.00%), lag-2 0/0, lag-3 0/0, baseline unavailable" in summary.out
    assert not summary.err


@pytest.mark.parametrize("minimum, status", [("0.001", 0), ("0.002", 1)])
def test_main_live_capture_and_analysis(tmp_path, monkeypatch, capsys, minimum, status):
    class LivePort(FakePort):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def reset_input_buffer(self):
            self.commands.append(b"flush")

    boot = capture.BOOT + b"\r\n"
    ready = capture.READY + b"\r\n"
    port = LivePort([boot, ready, ready, *(
        frame(slot, (slot - 1) * capture.PERIOD_US, ax=slot % 5)
        for slot in range(1, 102)
    )])

    def connect(name, baud, **kwargs):
        assert name == "COM42" and baud == 115200
        return port

    monkeypatch.setattr(capture.serial, "Serial", connect)
    assert capture.main(["--port", "COM42", "--seconds", "4", "--warmup-seconds", "0",
                         "--min-segment-hours", minimum, "--output", str(tmp_path)]) == status
    assert port.commands == [b"?", b"?", b"flush", b"S", b"X"]
    raw, = (path for path in tmp_path.glob("imu_*.csv") if not path.name.endswith(".malformed.csv"))
    rows = read_rows(raw)
    assert len(rows) == 101 and rows[-1]["elapsed_us"] == "4000000"
    assert read_rows(raw.with_suffix(".malformed.csv")) == []
    outputs = list(tmp_path.glob("allan_*.csv"))
    if status:
        assert not outputs
        assert "below the 0.002 h minimum" in capsys.readouterr().err
    else:
        output, = outputs
        assert read_rows(output)[0]["overlapping_pairs"] == "100"


def test_full_day_offline_csv_with_two_lost_slots(tmp_path, capsys):
    raw = tmp_path / "full_day.csv"
    final_slot = 2_160_001
    with raw.open("w", encoding="ascii") as stream:
        stream.write(",".join(capture.HEADER) + "\n")
        for start in range(1, final_slot + 1, 100_000):
            slots = np.arange(start, min(start + 100_000, final_slot + 1))
            slots = slots[(slots != 540_001) & (slots != 1_620_001)]
            elapsed = (slots - 1) * capture.PERIOD_US
            data = np.zeros((len(slots), len(capture.HEADER)), dtype=np.int64)
            data[:, :3] = np.column_stack((slots, elapsed % capture.WRAP_US, elapsed))
            data[:, 3] = slots % 7
            data[:, -1] = 25
            np.savetxt(stream, data, fmt="%d", delimiter=",")
        assert elapsed[-1] // capture.WRAP_US == 20
    assert capture.main(["--analyze-only", str(raw), "--output", str(tmp_path)]) == 0
    summary = capsys.readouterr().out
    assert "2,159,999 samples, 2 missed slots" in summary
    assert "slots 540002" in summary and "1,079,999 of 2,159,999 samples" in summary
    output, = tmp_path.glob("full_day_allan_*.csv")
    results = np.genfromtxt(output, delimiter=",", names=True)
    assert results[0]["overlapping_pairs"] == 1_079_998
    assert results[-1]["tau_s"] > 4000
