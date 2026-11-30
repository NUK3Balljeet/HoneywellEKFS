"""Explicit versioned HWA2 logger. Never auto-discovers or opens a port on import."""
import argparse
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from honeywell_nav.acquisition_hwa2 import Recorder2,reexport


def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_mutually_exclusive_group(required=True)
    s.add_argument('--port');s.add_argument('--input-bytes');s.add_argument('--reexport');p.add_argument('--output',required=True);p.add_argument('--seconds',type=float);p.add_argument('--asset',default='UNVERIFIED')
    args=p.parse_args()
    if args.reexport:reexport(args.reexport,args.output);return
    if args.port and (args.seconds is None or args.seconds<=0):p.error('Explicit port and positive --seconds required; opening can reset the target')
    with Recorder2(args.output,args.asset) as r:
        if args.input_bytes:
            with Path(args.input_bytes).open('rb') as f:
                for chunk in iter(lambda:f.read(512),b''):r.consume(chunk)
        else:
            import serial
            with serial.Serial(args.port,115200,timeout=.1) as port:
                end=time.monotonic()+args.seconds
                while time.monotonic()<end:
                    data=port.read(min(4096,max(1,port.in_waiting)))
                    if data:r.consume(data)


if __name__=='__main__':main()
