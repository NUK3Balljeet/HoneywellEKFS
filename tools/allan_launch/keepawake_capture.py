"""Run tools/capture_allan.py with the system kept awake for the life of this process.

Usage (cwd = repo root): py -u allan_launch/keepawake_capture.py <capture_allan args...>
SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) lasts until the
process exits; no Windows power settings are changed.
"""
import ctypes
import runpy
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

previous = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
print(f"KEEPAWAKE set (SetThreadExecutionState returned {previous:#x}; 0 would mean failure)",
      flush=True)
if not previous:
    sys.exit("KEEPAWAKE failed; not starting capture")
sys.argv = ["tools/capture_allan.py", *sys.argv[1:]]
runpy.run_path("tools/capture_allan.py", run_name="__main__")
