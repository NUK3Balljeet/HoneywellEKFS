"""Explicit evidence promotion; no format-only SensorContract generation."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.acquisition_admission import promote_capture
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('capture');p.add_argument('evidence');p.add_argument('--output',required=True);a=p.parse_args()
    path,_=promote_capture(a.capture,a.evidence,a.output);print(path)
