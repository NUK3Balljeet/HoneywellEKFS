# Allan variance code walkthrough

Read-only copies taken 2026-11-21 while the 24 h capture was recording. Nothing on the PC was edited, run, or opened besides these three source files.

Files: `sensor_calibration.py` (the estimator), `capture_allan.py` (logger + analysis), `test_capture_allan.py` (31 tests). One more Allan test lives in `tests/test_hardware_acquisition.py`.

---

## 1. The estimator: `src/honeywell_nav/sensor_calibration.py` (`allan_deviation`, line 139)

```python
def allan_deviation(samples,times_s,*,cluster_sizes,maximum_relative_jitter,provenance):
    evidence(provenance,'verified conversion times and SI units')
    a=vectors(samples,20);t=np.asarray(times_s,float)
    if t.shape!=(len(a),) or np.any(~np.isfinite(t)) or np.any(np.diff(t)<=0):raise ValueError('valid increasing epochs required')
    dt=np.diff(t);step=float(np.median(dt));tolerance=finite(maximum_relative_jitter,'jitter tolerance',positive=True)
    if np.max(np.abs(dt-step))/step>tolerance:raise ValueError('irregular/gapped epochs cannot enter uniform Allan analysis')
    cumulative=np.vstack((np.zeros((1,3)),np.cumsum(a,axis=0)));rows=[]
    for m in cluster_sizes:
        if not isinstance(m,int) or m<1 or 3*m>len(a):raise ValueError('cluster size must leave at least three intervals')
        means=(cumulative[m:]-cumulative[:-m])/m;delta=means[m:]-means[:-m]
        rows.append(dict(tau_s=m*step,deviation=np.sqrt(.5*np.mean(delta**2,axis=0)),overlapping_pairs=len(delta)))
    return dict(points=rows,provenance=provenance,navigation_admitted=False, ...)
```

What it does:
- **Guards first.** Needs a provenance note, at least 20 finite N×3 samples, and strictly increasing times. If any sample interval differs from the median by more than the jitter tolerance (5 % in the capture), it refuses. Gaps are never filled or resampled.
- **Overlapping Allan deviation.** A running sum lets it compute the average of every window of `m` samples in one step. It then differences averages that are `m` samples apart and takes `sqrt(½ · mean(diff²))` per axis. That is the standard overlapping ADEV at τ = m·Δt.
- `overlapping_pairs` = N − 2m + 1, the number of differences behind each point.
- It does not fit noise density or bias instability and marks the result `navigation_admitted=False`; that step is left explicit.

## 2. The analysis: `tools/capture_allan.py`

Constants: 40 ms period (25 Hz), 32-bit `micros()` wrap, gap limit 1 s, missed slots must be under 0.01 %, jitter 5 %, minimum analyzed segment 6 h.

**Recording (`record`, `parse_sample`, `crc8`).** Each serial line is `IMU,slot,micros,ax,ay,az,gx,gy,gz,calib,temp,CRC,END`. Lines with a bad CRC-8 or bad format go to a `.malformed.csv` log and are skipped. It unwraps the `micros()` rollover, aborts on an Arduino reboot or slot restart, after three inconsistent frames in a row, or when no valid frame arrives for 5 s.

**Segment selection (`select_segment`, line 230).**
```python
missing = int(slots[-1]) - len(slots)
if missing * MISSING_RATE_DENOMINATOR >= slots[-1] or max_gap > MAX_GAP_US:
    raise ValueError("Capture failed timing limits ...")
breaks = (~adjacent) | (np.abs(intervals - median_us) > MAX_RELATIVE_JITTER * median_us)
...
index = int(np.argmax(durations))   # longest unbroken run
if duration_hours < min_segment_hours: raise ValueError(... "below the 6 h minimum")
```
It checks the whole run against the timing limits, splits it wherever a slot is missing or an interval is off by more than 5 %, and keeps only the longest clean piece. No interpolation.

**Analysis (`analyze`, line 273).**
```python
sizes = sorted(set(np.geomspace(1, len(data) // 10, num=45).astype(int).tolist()))
accel = data[:, 3:6] / 100              # BNO055 counts -> m/s^2
gyro = np.deg2rad(data[:, 6:9] / 16)    # counts -> deg/s -> rad/s
estimates = [allan_deviation(values, times, cluster_sizes=sizes, maximum_relative_jitter=0.05, ...)
             for values in (accel, gyro)]
```
About 45 log-spaced cluster sizes, stopping at N/10 so the longest τ still has at least ten independent clusters. Output CSV: `tau_s, overlapping_pairs`, ADEV per axis, and AVAR (ADEV²) per axis.

**Repeat screen (`summarize_duplicates`).** Before the Allan step it counts how often each axis repeats the same value at lags 1, 2, 3 (never across a gap). If lag-1 repeats exceed the lag-2/3 baseline by more than 5 points, split by even/odd slot, it warns about possible stale (held) sensor reads, and notes that filtered fresh data can do that too.

## 3. The tests: `tests/test_capture_allan.py`

| Group | What it proves |
|---|---|
| Startup, malformed lines, CRC-8 (`0xF4` for "123456789") | Bad frames are logged and skipped; good ones kept |
| `micros()` rollover | Elapsed time keeps counting past 2³² µs |
| Watchdog, 3 inconsistent frames, reboot | Capture stops safely and sends `X` |
| Missed slot / gap limits | 0.01 % and 1 s limits are enforced exactly; the longest clean segment is chosen |
| **`test_analyze_only_white_noise_and_random_walk`** | The core math check (below) |
| 6 h minimum | A 2-minute file is rejected; raw CSV kept |
| Repeat screen (9 tests) | Counts per axis, skips gaps, follows slot parity, no false alarm from slow drift |
| Live capture with fake port | End-to-end: commands sent, 101 rows, Allan CSV written |
| Full-day file with 2 lost slots | 2.16 M samples, 20 wraps; picks the 1,079,999-sample half; longest τ > 4,000 s |

**The core math test** builds a synthetic 65,536-sample file: accel X is white noise (σ = 100 counts = 1 m/s²), gyro X is a random walk (steps of 20 counts). It runs the real `--analyze-only` path (with the serial port blocked so it cannot open hardware) and checks:
- Accel ADEV slope on log-log ≈ **−½** and value ≈ 1/√m (white noise theory).
- Gyro ADEV slope ≈ **+½** and value matches the exact random-walk formula `σ·√((2m²+1)/(6m))`.
- `overlapping_pairs` = N − 2m + 1, AVAR = ADEV², and the raw CSV is byte-for-byte unchanged (SHA-256).

**Extra test in `test_hardware_acquisition.py`:** `test_Allan_deviation_is_not_silently_resampled` checks ADEV falls with averaging on white noise, then adds a 0.1 s gap and confirms the estimator refuses it.
