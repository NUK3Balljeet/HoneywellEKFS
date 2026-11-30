# Honeywell IMU measurements — group handoff
Prepared November 17, 2026 (America/Chicago).

## Start here
1. Extract the ZIP before opening files.
2. Open `MEASUREMENT_INVENTORY.csv` in Excel to see every supplied data file, row counts, timestamp endpoints, original project location, duplicate relationships and SHA-256 hashes.
3. The main long capture is `data/HoneywellV5_20261117_005329.csv`: 106,467 samples over 84.56 minutes. Read `documentation/V5_SENSOR_VALIDATION.md` alongside it.
4. The earlier detailed capture is `data/HoneywellDashboard_20261116_005830.csv`: 2,183 samples over 260.996 seconds, despite the historical report's “180S” name. See `documentation/REAL_180S_SENSOR_ANALYSIS.md`.

## Contents and scope
- `data/`: every Honeywell measurement/summary CSV found at the project root, plus the long V5 recording preserved in the validation inputs. Original bytes and filenames are retained, including empty recordings and the duplicate RAW/STATIONARY files.
- `analysis/validated_analysis/`: authoritative V5 statistics, timing sidecar and plots. Older superseded V5 analyses are omitted.
- `analysis/stage83_v2/`: earlier recording statistics and plots.
- `documentation/`: validation reports, calibration guidance, original supplied V5 PDF and plot, and source provenance.
- `collection/`: saved project loggers, firmware sketches and recovered V5 producer variants for reference. Exact flashed build identity is not established.
- `analysis_scripts/`: related original analysis scripts. These are reference source; some require the full project's `src/` modules and dependencies and are not standalone applications.
- `FILE_MANIFEST.csv`: size, original project path and SHA-256 for every copied supporting file and data file.

This package covers real Honeywell captures located in this workspace. Synthetic protocol fixtures, simulated navigation outputs, satellite/RF files, build products and unrelated previous-team material are excluded. It does not claim to include recordings elsewhere on the computer or in unexpanded archives.

## Reading the columns
CSV files have headers; schemas vary by collector generation. Do not concatenate files without aligning columns and separating recording sessions.

| Field family | Nominal interpretation |
|---|---|
| ax, ay, az | Accelerometer vector, m/s²; includes gravity response, not raw ADC counts |
| gx, gy, gz | Gyroscope vector, nominal deg/s; convert by pi/180 for rad/s |
| mx, my, mz | Magnetic vector, nominal microtesla; multiply by 1e-6 for tesla |
| linear_x/y/z or linx/liny/linz | Internally fused gravity-removed linear acceleration, m/s² |
| gravx/y/z | Internally fused gravity vector, m/s² |
| qw, qx, qy, qz | Dimensionless internally fused quaternion; do not assume a navigation-frame convention without verification |
| heading_deg, roll_deg, pitch_deg | Internally fused angles in degrees |
| pressure_hpa, reference_hpa, sea_level_hpa | Pressure/reference in hPa; multiply by 100 for Pa |
| temperature_c | Logged sensor temperature in °C |
| relative_alt_m, abs_alt_m | Pressure-derived altitude in metres; reference-dependent and unvalidated |
| cal_sys, cal_gyro, cal_accel, cal_mag | Internal calibration levels 0–3; not independent accuracy certification |
| seq | Serial record sequence; does not prove a unique physical sensor conversion |
| t_us / time_ms | Device clock in microseconds / milliseconds; resets and rollover must be handled per session |
| pc_received_utc | Host receipt timestamp, not the sensor conversion epoch |
| baro_new | Producer flag; consult validation report before interpreting freshness |
| sys_status, self_test, sys_error | Device status telemetry; retain as recorded |

Units are the documented producer interpretation, not independently traceable calibration. Static SUMMARY files have their own metric-based layout; inspect their headers rather than treating them as samples.

## Known limitations
- The long V5 recording contains a device-clock rollover and missing sequence numbers 23499 and 23500. Its periodic status queries introduce approximately 200 ms stalls. Use the supplied timing sidecar and validation report; ordinary uniform-sampling Allan analysis is not justified.
- Three root captures contain headers only; they are retained and marked in the inventory.
- RAW and STATIONARY files for 20261112_223142 are byte-identical and must not be counted as independent experiments. Other duplicate relationships appear in the inventory.
- Earlier fused orientation can remain constant while vector channels change. Magnetic calibration, pressure altitude references, exact build/configuration and sensor freshness have unresolved limitations.
- These are diagnostic measurements. The existing validation does not admit calibrated real-data ES-EKF replay. No samples have been corrected, interpolated or removed in this handoff.
- Filename times are collector labels; they are not by themselves synchronized UTC acquisition epochs.

## Opening and checking
Excel, MATLAB and Python can read the CSVs. No software is required to view the README, inventory, PDF or plots. A minimal Python example is:

```python
import csv
with open('data/HoneywellV5_20261117_005329.csv', newline='') as f:
    for sample in csv.DictReader(f):
        acceleration = tuple(float(sample[k]) for k in ('ax', 'ay', 'az'))
```

Collection scripts can open serial ports and firmware upload changes the device. Inspect port settings and the included acquisition guidance before intentionally running collection tools. Viewing existing data requires no hardware connection.

To verify a file in PowerShell, run `Get-FileHash -Algorithm SHA256 .\data\<filename>` and compare against the inventory. The archive was checked for ZIP integrity and each copied member was verified against its source SHA-256.
