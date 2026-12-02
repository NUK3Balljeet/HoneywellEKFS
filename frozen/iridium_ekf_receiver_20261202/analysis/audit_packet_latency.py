"""Measure archived RF-marker to post-pairing availability, excluding EKF compute.

Run from the bundle root with python analysis/audit_packet_latency.py.
The default writes a CSV to stdout. Only events deliverable by the last output
tick enter the counts. Some events can be dropped later by the estimator.
"""
import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.stationary_pilots import PilotInputs


def measure(day):
    inputs = PilotInputs(ROOT, day)
    delays = defaultdict(list)
    for event in inputs.events():
        if event.available_s > math.floor(inputs.end_s):
            break
        delay_ms = 1000 * (event.available_s - event.time_s)
        delays[event.kind].append(delay_ms)
    groups = [('all', [v for group in delays.values() for v in group]), *sorted(delays.items())]
    for kind, values in groups:
        if values:
            median, p99, longest = np.percentile(values, [50, 99, 100])
            yield day, kind, len(values), f'{median:.2f}', f'{p99:.2f}', f'{longest:.2f}', sum(v > 200 for v in values)


def write_report(stream):
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(['run', 'kind', 'count', 'median_ms', 'p99_ms', 'max_ms', 'over_200_ms'])
    for day in ('1130', '1129', '1125'):
        writer.writerows(measure(day))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output:
        with args.output.open('w', newline='', encoding='utf-8') as stream:
            write_report(stream)
    else:
        write_report(sys.stdout)
