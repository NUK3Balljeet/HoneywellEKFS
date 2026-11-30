# 24-hour BNO055 Allan capture

The V5 collector calls a BNO055 status function that waits 200 ms every
25 samples. HoneywellAllan polls the six accelerometer and gyroscope axes on a
fixed 40 ms schedule with the BNO055 at address 0x28 in AMG non-fusion mode.
AMG exposes uncompensated accelerometer and gyro outputs and avoids the fusion
algorithm's automatic background calibration. The sketch programs and verifies
the accelerometer's 15.63 Hz and gyro's 12 Hz hardware bandwidth settings in
CONFIG mode. The [Bosch BNO055 data sheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf)
Table 3-8 (p. 29) gives the ACC_Config field values, and §3.7.1
(pp. 42–44) gives the accelerometer sample interval as 1/(2 × bandwidth).
[Bosch BMA280 Table 4](https://static6.arrow.com/aropdfconversion/be39992f9fc2c2fc0186eb6fd22efe2e252849e5/bst-bma280-ds000.pdf)
lists 64 ms at 7.81 Hz and 32 ms at 15.63 Hz. This predicts an internal
accelerometer update about every 32 ms, faster than the 40 ms poll period.
The 15.63 Hz accelerometer bandwidth exceeds the 12.5 Hz polling Nyquist
frequency, so some acceleration noise can alias. Both hardware filters have
finite roll-off. Short averaging times characterize this filtered capture chain.

The sketch uses the BNO055 alone. Missed deadlines and failed I2C reads leave
a gap in the slot counter. Timestamps mark the start of each IMU register read.
The host and firmware use the ALLAN3 protocol. Upload the current sketch
before using the updated logger. Each IMU frame carries a decimal CRC-8
(polynomial 0x07, initial value 0, no reflection or final XOR) over the
ASCII payload from `IMU,` through the signed temperature field. The CRC
field, `,END`, and line ending are outside the CRC. The checksum adds at
most four wire bytes, about 0.35 ms at 115200 baud with 8N1 framing.
The Uno formats the frame in a fixed stack buffer.

1. Open HoneywellAllan.ino in Arduino IDE and upload it to the Arduino Uno.
   The sketch uses the Adafruit BNO055 library. Close Serial Monitor and any
   other sensor logger before opening the port with Python.
2. From the project root, install dependencies with
   `py -m pip install pyserial numpy scipy`. Find the board's port with
   `py -m serial.tools.list_ports`.
3. Secure the IMU on a stable surface. Substitute the Arduino's port for COM8
   and verify the setup with a short recording.

   ```powershell
   py tools/capture_allan.py --port COM8 --seconds 120 --warmup-seconds 0 --min-segment-hours 0
   ```

4. Keep the IMU still, the Uno connected, and the computer awake. Start the
   full run with the command below. It allows 10 minutes for warm-up after
   device initialization, then captures 24 hours measured by the Arduino clock.

   ```powershell
   py tools/capture_allan.py --port COM8
   ```

The default output folder is allan_recordings. Use --output to select another
location. Allow at least 1 GB of disk space. The full run produces about
2.16 million samples. The raw CSV preserves slot, original micros() timestamp,
rollover-safe elapsed time, and six signed register counts. Each emitted sample
also includes the raw `calib_stat` byte (system, gyro, accelerometer and mag
levels from most to least significant two-bit fields) and signed
`bno_temp_c` from the BNO055's gyro temperature source. These registers are
read every slot. Calibration status is diagnostic in AMG. Acceleration
counts are divided by 100 for m/s². Gyroscope counts are divided by 16 for
degrees/s, then converted to radians/s for the analysis.

Malformed serial lines are counted and written to a companion
`imu_*.malformed.csv` with UTC receipt time, previous valid slot, reason, and
escaped bytes. CRC mismatches and isolated slot/timestamp inconsistencies are
logged and skipped.
Three inconsistent well-formed frames in a row, an explicit firmware boot
marker during capture, or five seconds without a valid sample ends capture
and preserves the recorded data.

Analysis requires strictly less than 0.01% missed slots (including leading
loss) and no spacing between received samples above 1 s. The 120-second smoke
test is short enough that even one missed slot exceeds the percentage limit.
The median spacing of consecutive slots must be within 5% of 40 ms. Within a
passing file, the logger splits on missed slots or intervals outside 5% of
that median and reports the longest segment's slot range and duration.
That segment must span at least six hours by default. Override this with
`--min-segment-hours` for a shorter test or existing recording. The logger
also prints an exploratory repeat screen for each axis. It counts identical
readings at lag 1 (sample i+1 equals sample i), lag 2 and lag 3. A pair
counts only when every slot from i to i+k is present, so no pair spans a gap.
The baseline is the mean of the lag-2 and lag-3 repeat rates, and the lag-1
repeat excess is the lag-1 rate minus that baseline in percentage points.
Slow drift such as thermal bias drift changes the value very little over one
to three slots, so it raises or lowers all three rates about equally. A
register read held for one extra poll adds repeats only at lag 1. For
reference the logger also prints the whole-run rate from the per-axis value
histogram (sum of squared frequencies). Drift widens that histogram, so this
older baseline understates repeats in long runs and is not used for warnings.

The baseline has two known blind spots. Fresh readings that are more
correlated at lag 1 than at lags 2–3, as the BNO055's hardware low-pass
filters can make them, also produce lag-1 excess. Holds that span three or
more polls add lag-2 and lag-3 matches as well, which raises the baseline and
hides part of the excess. A lag-1 excess is therefore not by itself evidence
of stale conversions.

The lag-1 pairs are split into two sets by whether the pair's starting slot
number is even or odd. Slot numbers are used rather than CSV row positions,
because a missed slot would otherwise swap the two sets partway through the
run. No sample appears twice within a set. A warning names the set (even-slot
or odd-slot) whose lag-1 rate exceeds the baseline by more than 5 percentage
points. The
screen runs only when that parity has at least 1,000 pairs and lags 2 and 3
each have at least 1,000 pairs. Otherwise it prints "insufficient pairs; no
screening". There is no significance test and the error rates are
uncalibrated, because pairs are serially dependent and share observations.

A separate descriptive line per axis reports the longest run of identical
gap-free readings and the fraction of samples in runs of three or more. Held
readings produce long runs, but quantization of a quiet stationary sensor can
too. An axis with no variation at all is noted, because its repeat rates
carry no information.

The logger computes overlapping Allan deviation, variance and pair counts for that
segment without interpolation. Timing failures preserve the raw CSV. The
longest averaging time leaves at least ten nonoverlapping clusters.
Overlapping pairs are correlated.

To reanalyze a recorded or partial HoneywellAllan raw CSV without opening a
serial port, run the following with your raw file path. This accepts ALLAN3
and ALLAN2 captures and the original HoneywellAllan NDOF CSV format.
CRC verification takes place before a live sample is written, so existing raw
CSV formats still apply. Keep track of
which sketch produced a file when comparing results.

```powershell
py tools/capture_allan.py --analyze-only .\allan_recordings\imu_EXAMPLE.csv
```

These estimates describe the configured BNO055 output at the Arduino polling times.
Internal conversion times and freshness are unverified. Physical stationarity
depends on the setup and any handling during the run.
