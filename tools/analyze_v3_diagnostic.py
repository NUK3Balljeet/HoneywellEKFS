"""Read-only V3 dashboard CSV diagnostics. Never opens hardware or admits data."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics

COLUMNS = ('time_ms ax ay az linear_x linear_y linear_z gx gy gz mx my mz '
           'heading_deg roll_deg pitch_deg pressure_hpa temperature_c relative_alt_m '
           'cal_sys cal_gyro cal_accel cal_mag').split()
GROUPS = {'accel': ['ax','ay','az'], 'linear': ['linear_x','linear_y','linear_z'],
          'gyro': ['gx','gy','gz'], 'mag': ['mx','my','mz']}


def stats(values):
    values = [v for v in values if math.isfinite(v)]
    if not values:
        return {'n': 0}
    return dict(n=len(values), minimum=min(values), maximum=max(values),
                mean=statistics.mean(values), median=statistics.median(values),
                sample_std=statistics.stdev(values) if len(values)>1 else None)


def analyze(path, label):
    source = Path(path)
    raw = source.read_bytes()
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig')))
    if next(reader, None) != COLUMNS:
        raise ValueError('Unsupported header; exact V3 dashboard CSV required')
    rows = []; malformed = []; nonfinite = {key: 0 for key in COLUMNS}
    for number, fields in enumerate(reader, 2):
        try:
            if len(fields) != len(COLUMNS):
                raise ValueError('field count')
            row = dict(zip(COLUMNS, map(float, fields)))
        except ValueError:
            malformed.append(number)
            continue
        rows.append(row)
        for key in COLUMNS:
            nonfinite[key] += not math.isfinite(row[key])
    intervals = []
    nonpositive = []; invalid_time = []; duplicates = []
    for i, (a,b) in enumerate(zip(rows,rows[1:]), 1):
        if not (math.isfinite(a['time_ms']) and math.isfinite(b['time_ms'])):
            invalid_time.append(i)
            continue
        dt = b['time_ms']-a['time_ms']
        if dt <= 0:
            nonpositive.append(i)
        else:
            intervals.append(dt)
        if all(a[k] == b[k] for k in COLUMNS):
            duplicates.append(i)
    median = statistics.median(intervals) if intervals else None
    timing = dict(positive_intervals_ms=stats(intervals),
                  nominal_logged_rate_hz=1000/median if median else None,
                  nonpositive_adjacent_indices=nonpositive,
                  nonfinite_adjacent_indices=invalid_time,
                  adjacent_exact_duplicate_indices=duplicates,
                  intervals_over_1_5_median=sum(x>1.5*median for x in intervals) if median else None,
                  limitation='Logged time_ms cadence only; long-interval flag is exploratory, not a loss/freshness test. No unwrap, interpolation, conversion IDs or physical epochs inferred.')
    groups = {}
    for name, keys in GROUPS.items():
        norms=[math.sqrt(sum(r[k]**2 for k in keys)) for r in rows if all(math.isfinite(r[k]) for k in keys)]
        repeated=sum(all(a[k]==b[k] for k in keys) for a,b in zip(rows,rows[1:]))
        groups[name] = dict(axes={k:stats([r[k] for r in rows]) for k in keys},
                            norm=stats(norms), identical_adjacent_vectors=repeated)
    pressure_bad = [i for i,r in enumerate(rows) if not (
        math.isfinite(r['pressure_hpa']) and 300<=r['pressure_hpa']<=1100 and
        math.isfinite(r['temperature_c']) and -40<=r['temperature_c']<=85)]
    calibration={}
    for k in COLUMNS[-4:]:
        counts={str(i):sum(r[k]==i for r in rows) for i in range(4)}
        calibration[k]=dict(counts=counts,invalid=sum(not math.isfinite(r[k]) or r[k] not in range(4) for r in rows),
                            transitions=sum(a[k]!=b[k] for a,b in zip(rows,rows[1:])))
    return dict(source=str(source.resolve()),sha256=hashlib.sha256(raw).hexdigest(),label=label,
                diagnostic_only=True,navigation_admitted=False,physical_verification=False,
                rows=len(rows),malformed_csv_lines=malformed,nonfinite_fields=nonfinite,
                timing=timing,vectors=groups,calibration=calibration,
                pressure=dict(nominal_pa=stats([r['pressure_hpa']*100 for r in rows if 300<=r['pressure_hpa']<=1100 and -40<=r['temperature_c']<=85]),
                              invalid_or_dashboard_blanked_row_indices=pressure_bad,
                              temperature_c=stats([r['temperature_c'] for r in rows]),
                              limitation='Dashboard blanks pressure, temperature and altitude together. Original rejected values/reason cannot be recovered; CSV count need not equal lifetime Bad baro.'),
                fused_orientation={k:stats([r[k] for r in rows]) for k in ('heading_deg','roll_deg','pitch_deg')},
                units='Nominal dashboard labels: accel m/s^2; gyro deg/s; mag uT; pressure hPa (x100 nominal Pa). Hardware scale/mounting unverified; no EKF conversion performed.',
                limitations=['No raw serial/CRC/sequence/boot identity/receipt times/mode history in this CSV.',
                             'Rejected GUI rows and queue evictions are absent; zero malformed CSV rows is not lossless transport proof.',
                             'Repeated vectors do not prove caching; changing vectors do not prove conversion freshness.',
                             'Stationary label is operator intent, not independent rest verification or bias calibration.',
                             'Fused orientation is diagnostic only, not an independent observation or heading reference.',
                             'Statistics are descriptive; no noise PSD, calibration covariance, initialization or SensorContract generated.'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv');p.add_argument('--label',required=True,choices=['stationary','motion','unspecified'])
    p.add_argument('--output',required=True)
    args=p.parse_args()
    result=analyze(args.csv,args.label)
    with Path(args.output).open('x',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(f"Diagnostic rows={result['rows']}; NOT ADMITTED; output={args.output}")


if __name__=='__main__':
    main()
