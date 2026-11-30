# Stage 8.2 — Windows PowerShell operator guide

Read HARDWARE_BRINGUP.md and complete E00 in BENCH_TEST_CHECKLIST.md first. **Sections 3–5 are future operator actions, not actions authorized or executed by this stage.** Paths, command-line flags and PowerShell syntax were checked locally; no device command below has been physically verified. Execute blocks separately, never paste this entire document into a shell. Keep all failed captures and backups.

## 1. Setup and software-only checks

These commands do not open a serial port. Dependency locations are the existing Stage 8.1 local environment; if missing, stop and restore the documented dependencies rather than guessing versions.

```powershell
$Project = 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
Set-Location -LiteralPath $Project
$env:PYTHONPATH = "$Project\src;$Project\tools;C:\Users\vardh\AppData\Local\Temp\honeywell-stage2-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage55-python-deps;C:\Users\vardh\AppData\Local\Temp\honeywell-stage6-python-deps"
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$Cli = 'C:\Users\vardh\AppData\Local\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
$Avrdude = 'C:\Users\vardh\AppData\Local\Arduino15\packages\arduino\tools\avrdude\8.0.0-arduino1\bin\avrdude.exe'
$AvrConf = 'C:\Users\vardh\AppData\Local\Arduino15\packages\arduino\tools\avrdude\8.0.0-arduino1\etc\avrdude.conf'
$CliConfig = Join-Path $Project 'docs\stage81_v1\compile_release\arduino-cli.yaml'
$ReleaseHex = Join-Path $Project 'docs\stage81_v1\compile_release\build\HoneywellAcquisition.ino.hex'
$Session = Get-Date -Format 'yyyyMMddTHHmmssfff'
python -m serial.tools.list_ports -v
python tools/bench_preflight.py --output "docs/stage82_v1/preflight_$Session.json"
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath $ReleaseHex
git -C firmware/HoneywellAcquisition status --short
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Regression failed' }
```

The archived application HEX SHA256 is `56869f5729f26a2fce169b7b738ed53641f186e169596c63a950a962a3852a08`. Check `build_identity_matches`, `compile_succeeded`, `source_hashes_match`, `library_hashes_match`, `tag_matches`, `firmware_tree_clean` and `within_UNO_application_flash` are true. Physical verification/admission booleans must remain false until independently established. Existing OS inventory shows only Bluetooth COM3/COM4, **no identified Uno**. Do not use those ports as a default. After independently approved connection, re-enumerate; match physical USB plug/unplug, hardware IDs and board markings. Enumeration alone is not MCU identification. Do not run an automatic scan that opens every serial port.

## 2. Manual stop before any target interaction

Complete electrical/identity checks, establish existing firmware and EEPROM ownership, record reset effects, and obtain operator approval for backup interaction. Backups through the serial bootloader may reset/run the old sketch. Determine whether that bootloader really implements EEPROM reads; if not, arrange a separately approved ISP read or obtain a specific preservation decision. Do not guess an ISP command without identifying the programmer and wiring.

## 3. Future approved backup (opens/resets target)

Run only after section 2 approval, with other serial applications closed. Enter the actual physically identified port and asset ID. The following uses only avrdude read operations with writes disabled; it does not guarantee that the existing application will leave EEPROM unchanged during reset.

```powershell
$Asset = Read-Host 'Enter the photographed board asset ID'
$Port = Read-Host 'Enter the physically verified Uno COM port'
if ([string]::IsNullOrWhiteSpace($Asset) -or $Port -notmatch '^COM[0-9]+$') { throw 'Asset and verified port required' }
$BackupApproval = Read-Host "After signed E00 inspection, type BACKUP $Asset $Port to approve reset/read interaction"
if ($BackupApproval -cne "BACKUP $Asset $Port") { throw 'No backup approval' }
$Backup = Join-Path $Project "docs\stage82_v1\backup_$(Get-Date -Format 'yyyyMMddTHHmmssfff')"
if (Test-Path -LiteralPath $Backup) { throw 'Backup directory already exists' }
New-Item -ItemType Directory -Path $Backup -ErrorAction Stop | Out-Null
Push-Location -LiteralPath $Backup
try {
    & $Avrdude '-C' $AvrConf '-p' 'atmega328p' '-c' 'arduino' '-P' $Port '-b' '115200' '-D' '-n' '-U' 'flash:r:flash_before.hex:i' '-U' 'eeprom:r:eeprom_before.hex:i' 2>&1 | Tee-Object -FilePath 'backup_console.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Backup failed; preserve output and stop' }
    Get-FileHash -Algorithm SHA256 -LiteralPath 'flash_before.hex','eeprom_before.hex' | Format-List | Out-File 'backup_hashes.txt'
} finally { Pop-Location }
```

Record actual signature, sizes and meaningful EEPROM access verification, including journal region, before accepting this as a backup. Repeated identical dumps are insufficient. Never add `-F`, erase/unlock options or memory writes. This command cannot establish fuse/lock/bootloader preservation or restore feasibility by itself.

## 4. Future approved upload — hard stop in this stage

Do not execute until signed E00, backup/ownership review and restore plan are complete. Retain the signed approval record with the exact asset, port and HEX hash. This block does **not** substitute for those manual checks. It uploads the existing application image and verifies flash; it does not compile or intentionally burn a bootloader.

```powershell
$ExpectedHexHash = '56869f5729f26a2fce169b7b738ed53641f186e169596c63a950a962a3852a08'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $ReleaseHex).Hash.ToLowerInvariant() -ne $ExpectedHexHash) { throw 'Release image changed' }
$SignedApproval = Read-Host 'Enter the existing signed inspection, preservation and upload approval file path'
if (-not (Test-Path -LiteralPath $SignedApproval -PathType Leaf)) { throw 'Signed approval record required' }
$UploadApproval = Read-Host "Type UPLOAD $Asset $Port to approve this specific application upload"
if ($UploadApproval -cne "UPLOAD $Asset $Port") { throw 'No upload approval' }
& $Cli --config-file $CliConfig upload --fqbn arduino:avr:uno --port $Port --input-file $ReleaseHex --verify
if ($LASTEXITCODE -ne 0) { throw 'Upload failed; preserve console output and stop' }
```

Capture the upload console in the operator's evidence record. Do not change target type or signature options to force a mismatch through. No physical upload approval was requested or granted in Stage 8.2.

## 5. Future approved acquisition and inspection

Opening the logger can cause another DTR reset and boot journal write; obtain that approval too. Use a new output directory and preserve startup bytes. Close Arduino Serial Monitor first. For each experiment change the duration deliberately and record the experiment ID; do not overwrite previous output.

```powershell
$Capture = Join-Path $Project "docs\stage82_v1\capture_$(Get-Date -Format 'yyyyMMddTHHmmssfff')"
$ResetApproval = Read-Host "Type LOG $Asset $Port to approve serial open and possible reset"
if ($ResetApproval -cne "LOG $Asset $Port") { throw 'No acquisition approval' }
python tools/log_acquisition.py --port $Port --seconds 180 --asset $Asset --output $Capture
if ($LASTEXITCODE -ne 0) { throw 'Capture failed; preserve all artifacts' }
python tools/analyze_acquisition.py $Capture --output "$Capture.analysis.json"
if ($LASTEXITCODE -ne 0) { throw 'Analysis failed' }
$Manifest = Get-Content -Raw -LiteralPath (Join-Path $Capture 'manifest.json') | ConvertFrom-Json
$Manifest | ConvertTo-Json -Depth 20
$Rows = Import-Csv -LiteralPath (Join-Path $Capture 'telemetry.csv')
$Rows | Select-Object -First 5 | Format-List
$Rows | Select-Object -Last 5 | Format-List
Get-ChildItem -LiteralPath $Capture
```

Review manifest counts, boot metadata and event artifacts against E01; inspect all samples/counter changes, not just the first/last five. The analysis tool summarizes diagnostics and hashes; it does not certify every physical acceptance criterion. Keep `navigation_admitted=false` and `physical_verification=false` in logger output. Do not hand-edit them or populate physical fields with packet sequences/read timestamps.

For an interrupted logger, retain partial bytes/events and explain missing metadata; do not splice boots into a clean run. Re-export is software-only and creates a new destination:

```powershell
$Reexport = "$Capture.reexport"
python tools/log_acquisition.py --reexport $Capture --output $Reexport
if ($LASTEXITCODE -ne 0) { throw 'Re-export failed' }
```

## 6. Evidence and calibration

Use E02–E09 before preparing hash-bound requests for `tools/calibrate_acquisition.py`; inspect its `--help` and the existing Stage 8.1 schemas/examples. Do not insert dummy reference vectors, timing IDs, covariance or calibration parameters merely to exercise admission. `acquisition_admission.promote_capture` and the existing SensorContract adapter remain authoritative software guards, with physical evidence reviewed independently. No promotion/replay command is offered for the currently unverified hardware.

Verification records: `docs/stage82_v1/command_syntax.json`, local tool-help files and `preflight.json`. CLI 1.6.0 and avrdude 8.0-arduino.1 help verified the displayed flags; hardware execution remains NOT RUN.
