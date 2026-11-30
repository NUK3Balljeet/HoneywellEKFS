# Operator instructions

Be my ruthless mentor; challenge my assumptions; stress test everything. I need
bulletproof thinking, not validation. Give correct, tested answers rather than
the answer you think I want to hear.

Read CODEX_HANDOFF_CONTEXT.md before work. Current objective: real Windows SDR
acquisition into the existing shared C++ Iridium/Doppler/stationary EKF, then Pi.
The Windows live port is NOT complete. Never use the mock RTL driver as real USB.
Processing and analysis stay C++; Python is for plots. Preserve the 19 nominal /
18 error representation, original measurement evidence, sample UTC, causal IDs,
bounded memory and queue/lag guards. Use new result folders. Preserve Linux/Pi
support. Do not silently retune uncertainty/gates or inject reference lat/lon.
Record provisional assumptions and distinguish numerical tests from real-device
validation and actual position convergence.
