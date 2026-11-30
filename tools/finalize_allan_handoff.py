"""Assemble documentation/manifests and ZIP for the Nov17 V5 sensor handoff."""
from pathlib import Path
import csv
import hashlib
import json
import shutil
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
P=ROOT/'deliverables/Honeywell_Allan_Variance_Handoff_20261117'

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while b:=f.read(8*1024*1024):h.update(b)
    return h.hexdigest()

def write(name,text): (P/name).write_text(text.strip()+'\n',encoding='utf-8')

def run():
    q=json.loads((P/'quality/quality_summary.json').read_text());raw=P/'data'/q['source_filename']
    original=Path('C:/Users/vardh/Downloads')/raw.name
    if digest(original)!=digest(raw) or digest(raw)!=q['source_sha256']:raise RuntimeError('original/snapshot hash mismatch')
    for name in ['Adafruit_BNO055.h','LICENSE','library.properties']:
        shutil.copyfile(ROOT/'libraries/Adafruit_BNO055'/name,P/'provenance'/('BNO055_'+name if name!='Adafruit_BNO055.h' else name))
    write('README.md',f'''# Honeywell — six-hour V5 sensor recording handoff

Start here. This package contains the **unchanged original recording**, units/column definitions, timing diagnostics, a quality review, plots, producer-family source snapshots and reproducible read-only inspection scripts. It is prepared for Allan-variance/noise-characterization work; **Allan coefficients have not been fitted or approved**.

## Recording at a glance

- File: `data/{raw.name}`; **{q['rows']:,} rows**,41 columns,{q['bytes']:,}bytes.
- PC receipt range:2026-11-17 **14:53:44.118–21:11:24.496 UTC**, nominal local filename time08:53:44 America/Chicago.
- Recorded span: **6h17m40.378s by host endpoints**; diagnostic MCU elapsed6h17m39.479112s. PC UTC is not independently verified and steps backward once.
- Hardware family: BNO055 IMU + DPS310 pressure/temperature, V5 Arduino/115200baud telemetry. The exact flashed binary, mounting axes, environment and clock calibration are not attested.
- SHA256:`{q['source_sha256']}`.
- No missing saved sequence identifiers:5487–481147 inclusive. This is not proof every internal sensor conversion was sampled.
- Target25Hz; median MCU loop interval40ms; achieved saved rate **20.991656Hz**. The data are **not uniformly sampled at25Hz or20.99Hz**.

## Important limitations before analysis

1. **Motion/handling is present** at the beginning and again around12,360–12,540s (roughly3h26m–3h29m), with a lasting attitude/acceleration-axis change. These minute-bin boundaries are review markers, not an approved exclusion mask. Gyro ranges reach−191.875 to+239.5deg/s on Y. Do not label the entire recording stationary, combine different orientations without an explicit method, or feed every row into a static-noise fit.
2. **19,026 intervals exceed100ms**. All follow the recovered V5 status-call sequence phase; observed maximum MCU interval233.588ms. Prior V5 source/library analysis identifies a200ms status-read delay. No rows have been dropped or interpolated here to hide it.
3. **Five32-bit `micros()` rollovers** were consistently reconstructed only in a separate diagnostic sidecar. Original `t_us` is unchanged. These are loop/poll timestamps before sequential reads, not synchronized sensor conversion timestamps.
4. **One PC-clock reversal**,−7.977s between saved rows202698 and202699 (CSV physical line202701 for the latter). Sequence and MCU time continue. Do not use host timestamps as a monotonic sampling clock. The event is retained in `quality/timing_events.csv`.
5. Calibration status changes during the recording. All gyro-calibration values are3, but only441,813rows have all four levels3. Status3 alone does not prove stationarity or constant bias. All system-error values are0 and self-test values15; these are cached/status telemetry, not independent tests each sample.
6. DPS310 temperature is **barometer/board temperature**, not measured IMU die temperature or ambient temperature. Pressure drift and derived altitude are not independent vertical motion truth. Only rows with `baro_new=1` represent a newly fetched barometer observation; held rows are preserved.

## Package layout

|Path|Purpose|
|---|---|
|`data/`|Original byte-for-byte CSV; unfiltered|
|`DATA_DICTIONARY.csv`|Each column's unit, origin and caveats|
|`ANALYST_HANDOFF.md`|Analysis requirements and requested return products|
|`OPERATOR_NOTES_TEMPLATE.md`|Missing mounting/environment/handling details for the recorder to fill|
|`quality/quality_summary.json`|Machine-readable counts, timing, state distributions|
|`quality/timing_sidecar.csv`|Row-aligned diagnostic MCU unwrapping; original row/sequence identifiers|
|`quality/timing_events.csv`|Five rollovers and the PC-clock reversal|
|`quality/column_statistics.csv`, `minute_statistics.csv`|Descriptive statistics; minute bins are display/review products|
|`quality/recording_overview.png`, `timing_diagnostics.png`|Motion/thermal/pressure and timing overview|
|`scripts/inspect_recording.py`|Reproduce quality outputs; no serial/device access|
|`scripts/read_example.py`|Load primary IMU axes and convert gyrodeg/s to rad/s|
|`scripts/verify_checksums.py`|Verify every packaged file before use|
|`provenance/`|Recovered source family and snapshot provenance; **do not run dashboard/flash sketch**|
|`evidence/`|User-supplied dashboard screenshot during recording, not final counts|
|`SHA256SUMS.txt`|Integrity manifest, relative portable paths|

## Quick start

Use Python with NumPy and Matplotlib. From the extracted package root:

```powershell
python scripts/verify_checksums.py
python -m pip install -r requirements.txt
python scripts/read_example.py
python scripts/inspect_recording.py --csv data/{raw.name} --output quality_reproduced
```

The verification script needs only Python's standard library. The inspection command creates a new output directory and never overwrites the CSV or opens COM8. Memory requirement is several hundredMB for the numeric table/plots. Requirements are minimal analysis dependencies, not a certified locked environment; actual versions used are recorded in `provenance/analysis_environment.json`.

Do not open and save the original CSV through Excel: the file has475,661 rows but raw timestamp formatting and byte integrity must be preserved. Derived work should go in a new directory. No GNSS/Iridium recordings, HWA1/HWA2 data, EKF changes, calibration coefficients or navigation claims are included.
''')
    write('ANALYST_HANDOFF.md','''# Request to the receiving analyst

Please characterize accelerometer and gyroscope noise using this V5 recording and return a reproducible Allan-deviation/variance analysis **only for defensible intervals and timing assumptions**. The original samples and all warnings must remain intact.

Primary channels: `ax,ay,az` in m/s² and `gx,gy,gz` in degrees/second. For SI angular rate multiply byπ/180 once. Treat axes separately; do not use vector magnitude as a substitute for per-axis noise. Do not integrate angular rate and then pass it to an estimator expecting rate/frequency input. Do not use fused heading/quaternion or linear/gravity estimates as independent raw IMU noise channels. The BNO055 output is internally processed/calibrated and quantized, not unfiltered ADC samples; coefficients characterize this acquisition/output chain, not automatically intrinsic sensor noise.

Timing is the main qualification: a standard equally spaced Allan estimator cannot be applied to all rows by setting rate25Hz or20.991656Hz. Use the separate reconstructed loop-time axis to inspect pauses; conversion-time uncertainty remains. State explicitly whether the approach uses short contiguous approximately uniform stretches, a justified irregular-time estimator, or explicit time binning/resampling. Preserve a mapping to original rows; report the estimator's assumptions and the sensitivity to timing/handling choices. Interpolation or averaging modifies the noise spectrum and cannot recover missing sensor conversions. A short uniform stretch between periodic pauses does not support long integration times just because the total recording lasts six hours.

Review `recording_overview.png`, minute statistics, all three gyro axes and acceleration/orientation changes before defining stationary candidates. Handling appears at the beginning and a major later event near12,360–12,540s (~3h26m–3h29m) changes orientation. Inspect raw neighboring rows to establish event boundaries; minute bins only locate the review region. The package does not choose a preferred interval or silently discard warmup. Define exclusion rules and warmup criteria before fitting slopes; record start/end row, elapsed time, original sequence, reason, calibration state and temperature range for each interval. Calibration-state transitions may change bias; full-scale stationarity has not been independently verified.

Pressure/temperature and magnetometer are supporting diagnostics. Use `baro_new` to distinguish fresh pressure samples; repeated held values are not new measurements. Barometric altitude includes QNH/baseline assumptions and weather. DPS310 temperature is not direct IMU temperature. Do not infer a temperature compensation curve solely by fitting long-term drift in this single recording.

Requested return products:

1. Exact code/dependency versions, original CSV hash, selected intervals, exclusions and preprocessing log.
2. Per-axis Allan **deviation** curves with units, averaging timesτ, valid term/pair counts and uncertainty/finite-data limitations; if reporting variance, label it distinctly.
3. Explicit timing method, native/output quantization considerations and comparisons across defensible interval/timing choices.
4. Fitted noise coefficients only where a supported slope region exists, with convention, units, fittedτ range and confidence limitations. Mark unsupported terms unavailable rather than extrapolating.
5. A statement distinguishing observed output noise from sensor-intrinsic noise, repeatability across intervals and the need for independent repeat recordings.

Do not infer EKF covariance/Q values directly from a plot without documenting continuous/discrete units, integration model and axis/frame mapping. No production EKF admission or accuracy validation is authorized by this handoff. Existing navigation code and hardware are outside the package's analysis scope.
''')
    write('OPERATOR_NOTES_TEMPLATE.md','''# Recording operator notes — unknown until completed

User described this as a six-hour Allan-variance measurement. The screenshot is during recording. Fill only facts you can establish; leave unknown values unknown.

- Recorder/operator and contact:
- Exact Arduino board, BNO055/DPS310 module identifiers and flashed firmware/library/build versions:
- Sensor mounting, which physical direction each axis points, orientation and surface/isolation:
- Intended stationary period; when you touched/moved/reoriented/calibrated the device (especially the beginning and roughly3h26m–3h29m into recording):
- Power-on time, warmup before CSV start, power source and cable/USB setup:
- Room/location, ambient temperature, HVAC/vibration/magnetic disturbances:
- Any disconnects, PC clock/time-sync changes, sleep/power changes or messages:
- Whether the final file was intentionally stopped at21:11:24UTC:
- Independent temperature/survey/time-reference measurements, if any:

Do not reconstruct these facts from fitted sensor noise. The packaged source family is a provenance aid, not proof of the exact binary used.
''')
    write('HANDOFF_MESSAGE.txt',f'''Honeywell V5 Allan-variance data handoff — November17,2026

Attached is the full475,661-row recording ({raw.name}), approximately6h18min, with checksums, units, timing sidecar, quality plots, source-family provenance and reproduction scripts.

Please read README.md and ANALYST_HANDOFF.md before fitting Allan curves. The recording has periodic V5 acquisition pauses, five micros() rollovers, one host-clock reversal and handling/motion at the beginning and near3h28m. It is not a uniformly sampled25Hz stationary dataset. No data have been filtered or interpolated and no noise coefficients have been claimed.

Please return per-axis results with explicit interval selection, timing assumptions, uncertainty limitations and reproducible code. Missing operator/environment facts are listed in OPERATOR_NOTES_TEMPLATE.md.
''')
    write('requirements.txt','numpy>=1.24\nmatplotlib>=3.7')
    write('scripts/read_example.py','''"""Load preserved V5 axes; no resampling, interval selection or Allan fit."""
from pathlib import Path
import csv
import numpy as np
root=Path(__file__).resolve().parents[1]
path=root/'data/HoneywellV5_20261117_085344.csv'
with path.open(newline='') as f:header=next(csv.reader(f))
names=['ax','ay','az','gx','gy','gz']
axes=np.loadtxt(path,delimiter=',',skiprows=1,usecols=[header.index(k) for k in names])
time=np.loadtxt(root/'quality/timing_sidecar.csv',delimiter=',',skiprows=1,usecols=5)
accel_mps2=axes[:,:3]
gyro_rad_s=np.deg2rad(axes[:,3:])
assert len(time)==len(axes)
print('Rows:',len(time),'elapsed seconds:',time[-1])
print('Acceleration m/s^2 shape:',accel_mps2.shape,'angular rate rad/s shape:',gyro_rad_s.shape)
print('Diagnostic loop time only. Review timing/handling before Allan analysis; no sample-rate assumption applied.')
''')
    write('scripts/verify_checksums.py','''"""Verify the extracted handoff without accessing any device."""
import hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
failed=[];count=0
for line in (root/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
    expected,name=line.split('  ',1);path=root/name;h=hashlib.sha256()
    if not path.is_file():failed.append(name);continue
    with path.open('rb') as f:
        while block:=f.read(8*1024*1024):h.update(block)
    count+=1
    if h.hexdigest()!=expected:failed.append(name)
if failed:raise SystemExit('FAILED: '+', '.join(failed))
print('PASS:',count,'packaged files verified')
''')
    descriptions={}
    def group(names,unit,origin,meaning):
        for name in names.split(','):descriptions[name]=(unit,origin,meaning)
    group('pc_received_utc','UTC text','PC dashboard','Host receipt/write time, millisecond formatted; not sensor conversion time; one backwards clock event')
    group('seq','count','MCU V5','Telemetry sequence identifier; preserved original integer; no saved sequence gaps in this file')
    group('t_us','microseconds uint32','MCU micros()','Loop timestamp before sequential sensor reads; wraps every 2^32 us; use diagnostic sidecar without editing this field')
    group('ax,ay,az','m/s^2','BNO055 accelerometer vector','Sensor-axis acceleration including gravity response; native axes/mounting not independently verified')
    group('gx,gy,gz','deg/s','BNO055 getVector gyroscope','Angular rate per sensor axis; multiply pi/180 for rad/s; internally processed/quantized output')
    group('mx,my,mz','microtesla','BNO055 magnetometer vector','Sensor-axis magnetic field; not an independent attitude truth')
    group('linx,liny,linz','m/s^2','BNO055 fused linear acceleration','Fusion-derived gravity-removed acceleration; not independent accelerometer noise samples')
    group('gravx,gravy,gravz','m/s^2','BNO055 fused gravity','Fusion-derived gravity vector')
    group('qw,qx,qy,qz','dimensionless','BNO055 fused quaternion','Scalar-first w,x,y,z; native BNO frame; no verified body-to-navigation mounting transform')
    group('heading_deg,roll_deg,pitch_deg','deg','BNO055 fused Euler','Native fused Euler angles; not validated navigation attitude; heading not independent ground truth')
    group('pressure_hpa','hPa','DPS310 via MCU','Pressure; cached between fresh events; multiply100 for Pa')
    group('temperature_c','degC','DPS310 via MCU','Barometer/board temperature, not a direct BNO die/ambient temperature measurement; cached')
    group('relative_alt_m','m','MCU pressure-derived','Height relative to MCU reference_hpa; pressure formula, not vertical truth')
    group('baro_new','0/1','MCU V5','1=fresh pressure/temperature event fetched in this loop; 0=held cached values')
    group('cal_sys,cal_gyro,cal_accel,cal_mag','integer0..3','BNO055 calibration telemetry','Reported calibration level; 3 is highest; not proof of stationarity, stable bias or accuracy')
    group('sys_status','integer code','BNO055 cached status','5 in all saved rows; status is checked periodically, not a fresh independent status per row')
    group('self_test','bitmask','BNO055 cached self-test','15=0x0F in all rows; library/firmware interpretation; cached')
    group('sys_error','integer code','BNO055 cached error','0 in all saved rows; not a comprehensive acquisition integrity guarantee')
    group('reference_hpa','hPa','MCU V5','Startup pressure baseline used for MCU relative altitude')
    group('abs_alt_m','m','Dashboard derived','QNH/sea_level_hpa pressure altitude estimate labeled MSL in UI; not surveyed altitude')
    group('sea_level_hpa','hPa','Dashboard user setting','QNH used for absolute altitude; not a pressure-sensor measurement')
    group('rel_height_m','m','Dashboard derived','Relative pressure height using selected dashboard/MCU baseline; not independent displacement')
    group('rel_baseline_hpa','hPa','Dashboard setting/MCU baseline','Pressure reference selected for dashboard relative height')
    assert set(descriptions)==set(q['columns'])
    with (P/'DATA_DICTIONARY.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['column','units','origin','meaning_and_cautions'])
        for k in q['columns']:w.writerow([k,*descriptions[k]])
    import sys
    for d in ['.audit_dependencies','src']:sys.path.insert(0,str(ROOT/d))
    import numpy,matplotlib
    (P/'provenance/analysis_environment.json').write_text(json.dumps(dict(python=sys.version,numpy=numpy.__version__,matplotlib=matplotlib.__version__,inspection_script_sha256=digest(P/'scripts/inspect_recording.py'),original_hash_verified_again_after_inspection=True),indent=2))
    with (P/'SHA256SUMS.txt').open('w',encoding='utf-8') as f:
        for p in sorted(P.rglob('*')):
            if p.is_file() and p.name!='SHA256SUMS.txt':f.write(digest(p)+'  '+p.relative_to(P).as_posix()+'\n')
    archive=P.with_suffix('.zip')
    if archive.exists():raise FileExistsError(archive)
    with ZipFile(archive,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(P.rglob('*')):
            if p.is_file():z.write(p,arcname=P.name+'/'+p.relative_to(P).as_posix())
    with ZipFile(archive) as z:
        if z.testzip() is not None:raise RuntimeError('ZIP integrity failure')
    archive.with_suffix('.zip.sha256').write_text(digest(archive)+'  '+archive.name+'\n',encoding='utf-8')
    print(json.dumps(dict(package=str(archive),bytes=archive.stat().st_size,sha256=digest(archive)),indent=2))

if __name__=='__main__':run()
