# Honeywell acquisition firmware 8.1.0

Source-only Uno R3 profile. Compiled for `arduino:avr:uno` with core 1.8.8;
**never flashed or physically tested in this stage**. See the workspace's
`HARDWARE_ACQUISITION.md` for the exact protocol, calibration and bench checklist.

The project-supplied Wire, BNO055 and DPS310 headers define hardware interfaces.
Checked register transactions replace high-level reads that hide failures.
BNO055 AMG outputs are register snapshots with unknown freshness. DPS310 uses
bounded commanded temperature/pressure reads with ready-low, ready-high, and
ready-clear checks. Command/read observations are not exact conversion times.
No fused quaternion or gravity-subtracted acceleration is transmitted.

`Config.h` records intended addresses, register bytes and poll/timeout settings.
`BuildIdentity.h` is generated from `.ino`/header hashes by the compile tool;
it is not a physical unit ID. `HWA_ASSET` must be assigned and verified before
bench data is described as belonging to a particular physical assembly.
The last 16 EEPROM bytes hold a two-slot boot journal: back up EEPROM and reserve
this region before any later upload. Erasure, interrupted writes and bootloader
reset-flag behavior still require testing. Host session UUIDs are also required.

Compile only, from workspace root, using installed libraries/cores:

```powershell
python tools/build_acquisition_firmware.py --cli <arduino-cli.exe> --data-dir <Arduino15> --output <new-build-folder>
```

There is deliberately no upload command in the tooling. This directory has its
own local Git history; the original workspace files are outside that repository.
Archive the source commit, build manifest and HEX hash with each future capture.

RAM usage reported by the compiler is static allocation, not a measured stack
watermark. Runtime I2C/serial hangs, clock behavior, axes/scales and actual
readiness/sampling must be verified on the actual board before EKF use.
