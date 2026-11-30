"""Explicit serial acquisition or raw-byte fixture capture; never auto-connect."""
import argparse
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.acquisition_logger import Recorder,reexport

def main():
    p=argparse.ArgumentParser();source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--port');source.add_argument('--input-bytes');source.add_argument('--reexport')
    p.add_argument('--output',required=True);p.add_argument('--asset',default='UNVERIFIED');p.add_argument('--seconds',type=float)
    args=p.parse_args()
    if args.reexport:reexport(args.reexport,args.output);return
    if args.port and (args.seconds is None or args.seconds<=0):p.error('live capture requires positive --seconds')
    with Recorder(args.output,asset_description=args.asset) as recorder:
        if args.input_bytes:
            with Path(args.input_bytes).open('rb') as stream:
                for chunk in iter(lambda:stream.read(512),b''):recorder.consume(chunk)
        else:
            import serial # imported ONLY on explicit live command
            # Opening an UNO serial port may toggle DTR and reset it. Capture all
            # bytes immediately; no startup discard or calibration suppression.
            with serial.Serial(args.port,115200,timeout=.1) as port:
                end=time.monotonic()+args.seconds
                while time.monotonic()<end:
                    chunk=port.read(min(4096,max(1,port.in_waiting)))
                    if chunk:recorder.consume(chunk)

if __name__=='__main__':main()
