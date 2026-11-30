"""Honeywell BNO055 + DPS310 stationary capture for Arduino Collector V5.

Install: py -m pip install pyserial
Usage:   py honeywell_stationary_capture.py --port COM8 --seconds 120

Writes complete raw telemetry, flagged stationary subset and a compact statistics CSV.
Do not open Arduino Serial Monitor or the dashboard while capturing.
"""
import argparse
import csv
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import serial

COLUMNS = [
    'seq', 't_us',
    'ax', 'ay', 'az', 'gx', 'gy', 'gz', 'mx', 'my', 'mz',
    'linx', 'liny', 'linz', 'gravx', 'gravy', 'gravz',
    'qw', 'qx', 'qy', 'qz',
    'heading_deg', 'roll_deg', 'pitch_deg',
    'pressure_hpa', 'temperature_c', 'relative_alt_m', 'baro_new',
    'cal_sys', 'cal_gyro', 'cal_accel', 'cal_mag',
    'sys_status', 'self_test', 'sys_error', 'reference_hpa'
]
INTS = {'seq', 't_us', 'baro_new', 'cal_sys', 'cal_gyro', 'cal_accel',
        'cal_mag', 'sys_status', 'self_test', 'sys_error'}
EXTRA = ['host_utc', 'stationary_candidate', 'quality_flags']


def parse_line(line):
    if not line.startswith('DATA,'):
        return None
    parts = line.strip().split(',')
    if len(parts) != len(COLUMNS) + 2 or parts[-1] != 'END':
        raise ValueError('unexpected V5 telemetry field count or missing END')
    values = parts[1:-1]
    d = {}
    for key, value in zip(COLUMNS, values):
        x = float(value)
        if key in INTS:
            if not math.isfinite(x):
                raise ValueError('non-finite integer field')
            d[key] = int(x)
        else:
            d[key] = x
    return d


def norm(*xs):
    return math.sqrt(sum(x*x for x in xs))


def check_stationary(d, previous):
    flags = []
    acc = norm(d['ax'], d['ay'], d['az'])
    gyro = norm(d['gx'], d['gy'], d['gz'])
    linear = norm(d['linx'], d['liny'], d['linz'])
    if not all(math.isfinite(x) for x in [acc, gyro, linear]):
        flags.append('invalid_imu')
    if abs(acc - 9.80665) > 1.2:
        flags.append('accel_not_near_gravity')
    if gyro > 3.0:
        flags.append('rotation_detected')
    if linear > 1.5:
        flags.append('linear_motion_detected')
    if not (300 <= d['pressure_hpa'] <= 1100 and -40 <= d['temperature_c'] <= 85):
        flags.append('invalid_baro')
    if min(d['cal_sys'], d['cal_gyro'], d['cal_accel'], d['cal_mag']) < 3:
        flags.append('calibration_below_3')
    if d['sys_error'] != 0:
        flags.append('bno_system_error')
    if previous is not None:
        if d['seq'] <= previous['seq']:
            flags.append('nonincreasing_sequence')
        if d['t_us'] <= previous['t_us']:
            flags.append('nonincreasing_timestamp')
    stationary = not any(x in flags for x in (
        'invalid_imu', 'accel_not_near_gravity', 'rotation_detected',
        'linear_motion_detected', 'nonincreasing_sequence', 'nonincreasing_timestamp'))
    return stationary, flags


def circular_stats_degrees(values):
    xs = [math.radians(x) for x in values if math.isfinite(x)]
    if not xs:
        return math.nan, math.nan
    s = sum(math.sin(x) for x in xs) / len(xs)
    c = sum(math.cos(x) for x in xs) / len(xs)
    mean = math.degrees(math.atan2(s, c)) % 360
    resultant = min(1.0, math.hypot(s, c))
    circ_std = math.degrees(math.sqrt(max(0, -2 * math.log(max(resultant, 1e-12)))))
    return mean, circ_std


def write_summary(path, records, stationary_records, duration, bad_rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['metric', 'value', 'unit', 'notes'])
        w.writerow(['elapsed_wall_time', round(duration, 2), 's', 'Timed capture period'])
        w.writerow(['valid_telemetry_rows', len(records), 'samples', 'All parsed V5 samples'])
        w.writerow(['stationary_candidate_rows', len(stationary_records), 'samples',
                    'Motion-only threshold filter; not proof of true stillness'])
        w.writerow(['malformed_telemetry_rows', bad_rows, 'samples', 'Unparsed DATA lines'])
        if len(records) > 1:
            dt_us = records[-1]['t_us'] - records[0]['t_us']
            if dt_us > 0:
                w.writerow(['effective_sample_rate', round((len(records)-1)*1e6/dt_us, 3), 'Hz',
                            'Based on Arduino timestamps; ignores possible micros wrap'])
        if not stationary_records:
            w.writerow(['WARNING', 'no stationary candidates', '',
                        'Check motion, correct firmware, serial speed and sensor calibration'])
            return
        for key in COLUMNS:
            if key in ('seq', 't_us'):
                continue
            data = [r[key] for r in stationary_records if math.isfinite(r[key])]
            if not data:
                continue
            if key == 'heading_deg':
                m, sd = circular_stats_degrees(data)
                w.writerow(['heading_deg_circular_mean', round(m, 6), 'degrees',
                            'Wrap-aware heading mean'])
                w.writerow(['heading_deg_circular_std', round(sd, 6), 'degrees',
                            'Wrap-aware heading scatter'])
            else:
                w.writerow([key + '_mean', round(statistics.mean(data), 6), '',
                            'Mean over candidate stationary rows'])
                w.writerow([key + '_std', round(statistics.stdev(data), 6) if len(data)>1 else 0.0,
                            '', 'Sample standard deviation'])


def main():
    ap = argparse.ArgumentParser(description='Record static Honeywell V5 sensor data')
    ap.add_argument('--port', default='COM8', help='Arduino serial port (default: COM8)')
    ap.add_argument('--seconds', type=float, default=120,
                    help='Capture duration in seconds (default: 120)')
    ap.add_argument('--baud', type=int, default=115200)
    ap.add_argument('--output', default=None, help='Output folder (default: next to script)')
    args = ap.parse_args()
    if args.seconds <= 0:
        ap.error('--seconds must be positive')
    out = Path(args.output).expanduser() if args.output else Path(__file__).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    raw_path = out / f'Honeywell_Static_RAW_{stamp}.csv'
    subset_path = out / f'Honeywell_Static_STATIONARY_{stamp}.csv'
    summary_path = out / f'Honeywell_Static_SUMMARY_{stamp}.csv'
    records, candidates = [], []
    bad_rows = 0
    previous = None
    started = time.monotonic()
    try:
        with serial.Serial(args.port, args.baud, timeout=0.5) as ser, \
             raw_path.open('w', newline='', encoding='utf-8') as raw_f, \
             subset_path.open('w', newline='', encoding='utf-8') as subset_f:
            raw_writer, subset_writer = csv.DictWriter(raw_f, COLUMNS + EXTRA), csv.DictWriter(subset_f, COLUMNS + EXTRA)
            raw_writer.writeheader()
            subset_writer.writeheader()
            print(f'Connected on {args.port}. Keep the sensor still for {args.seconds:g} seconds.')
            print('Recording raw samples and filtering candidate stationary samples. Ctrl+C stops early.')
            while time.monotonic() - started < args.seconds:
                text = ser.readline().decode('utf-8', errors='replace').strip()
                if not text.startswith('DATA,'):
                    continue
                try:
                    d = parse_line(text)
                except (ValueError, OverflowError):
                    bad_rows += 1
                    continue
                stationary, flags = check_stationary(d, previous)
                previous = d
                records.append(d)
                annotated = dict(d, host_utc=datetime.now(timezone.utc).isoformat(),
                                 stationary_candidate=int(stationary),
                                 quality_flags=';'.join(flags))
                raw_writer.writerow(annotated)
                if stationary:
                    candidates.append(d)
                    subset_writer.writerow(annotated)
                if len(records) % 100 == 0:
                    raw_f.flush()
                    subset_f.flush()
                    print(f'Samples: {len(records)} | Stationary candidates: {len(candidates)} | '
                          f'Heading: {d["heading_deg"]:.1f}° | Cal: '
                          f'{d["cal_sys"]}/{d["cal_gyro"]}/{d["cal_accel"]}/{d["cal_mag"]}')
    except KeyboardInterrupt:
        print('\nStopped early. Exporting collected data.')
    except serial.SerialException as e:
        print('Serial connection error:', e)
    finally:
        duration = time.monotonic()-started
        write_summary(summary_path, records, candidates, duration, bad_rows)
        print('\nExport complete:')
        print('  Raw:', raw_path.resolve())
        print('  Stationary subset:', subset_path.resolve())
        print('  Summary:', summary_path.resolve())
        print(f'  Parsed samples: {len(records)}; stationary candidates: {len(candidates)}')


if __name__ == '__main__':
    main()
