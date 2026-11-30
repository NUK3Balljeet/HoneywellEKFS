"""Open the Uno port, log boot output, send '?' only (never 'S'), report READY/BOOT."""
import sys
import time

import serial

port_name = sys.argv[1] if len(sys.argv) > 1 else "COM6"
with serial.Serial(port_name, 115200, timeout=0.5, write_timeout=1) as port:
    # Opening the port toggles DTR, which resets the Uno; collect boot output first.
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        line = port.readline()
        if line:
            print("boot:", line)
    for attempt in range(10):
        port.write(b"?")
        line = port.readline().strip()
        print(f"? reply {attempt}:", line)
        if line in (b"READY,ALLAN3",) or line.startswith(b"ERROR,"):
            break
