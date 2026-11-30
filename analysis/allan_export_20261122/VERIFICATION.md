# Verification

Checked 2026-11-22 02:21 UTC. Raw CSVs: header, partial last line, slot continuity (missed slots), ±32767 garbage values, all-zero accel rows (the first two rows after power-up are a known BNO055 start-up artefact in 0 s warm-up checks). Allan CSVs: all 14 columns present, no NaN, τ strictly increasing. CRC failures are logged by the capture in the `*.malformed.csv` files (rows there would be CRC or format failures).

| File | Type | Content | Result |
|---|---|---|---|
| 01_run1_main_10.76h\clean_pass_0-8.113h\imu_archive_prebump_allan_20261121T234956_178162Z.csv | Allan | 42 τ values, 0.04-2921 s, NaN 0, τ increasing True | OK |
| 01_run1_main_10.76h\clean_pass_0-8.113h\run1_clean_0-8.113h_raw.csv | raw | 730,200 rows, 8.113 h, max interval 40012 µs | OK |
| 01_run1_main_10.76h\full_pass_10.755h\imu_20261121T125414_924465Z_FINAL_allan_20261122T014149_373095Z.csv | Allan | 42 τ values, 0.04-3872 s, NaN 0, τ increasing True | OK |
| 01_run1_main_10.76h\run1_raw_imu_20261121T125414_924465Z.csv | raw | 967,968 rows, 10.755 h, max interval 40012 µs | OK |
| 02_early_run_2.25h_clean\clean_analysis\early_run_clean_0-2.249h_raw_allan_20261122T022142_939176Z.csv | Allan | 41 τ values, 0.04-810 s, NaN 0, τ increasing True | OK |
| 02_early_run_2.25h_clean\early_run_clean_0-2.249h_raw.csv | raw | 202,407 rows, 2.249 h, max interval 40004 µs | OK |
| 02_early_run_2.25h_clean\early_run_malformed.csv | malformed log | 0 logged lines | — |
| 02_early_run_2.25h_clean\early_run_raw_full_imu_20261121T100628_362134Z.csv | raw | 215,704 rows, 2.398 h, max interval 400004 µs | OK (known: failure at end); 91 missed, 2 values at ±32767 |
| 03_checks\launcher_check_2min_0403CT\allan_20261121T100337_735167Z.csv | Allan | 35 τ values, 0.04-12 s, NaN 0, τ increasing True | OK |
| 03_checks\launcher_check_2min_0403CT\imu_20261121T100337_735167Z.csv | raw | 3,002 rows, 0.033 h, max interval 40004 µs | OK; 2 all-zero accel rows |
| 03_checks\rewire_check_5min_0646CT\allan_20261121T124629_408092Z.csv | Allan | 38 τ values, 0.04-30 s, NaN 0, τ increasing True | OK |
| 03_checks\rewire_check_5min_0646CT\imu_20261121T124629_408092Z.csv | raw | 7,502 rows, 0.083 h, max interval 40004 µs | OK; 2 all-zero accel rows |
| 03_checks\rewire_check_5min_0646CT\imu_20261121T124629_408092Z.malformed.csv | malformed log | 0 logged lines | — |
| 03_checks\setup_check_new_location_60s_0753PM\allan_20261122T015318_716047Z.csv | Allan | 33 τ values, 0.04-6 s, NaN 0, τ increasing True | OK |
| 03_checks\setup_check_new_location_60s_0753PM\imu_20261122T015318_716047Z.csv | raw | 1,501 rows, 0.017 h, max interval 40004 µs | OK; 2 all-zero accel rows |
| 03_checks\setup_check_new_location_60s_0753PM\imu_20261122T015318_716047Z.malformed.csv | malformed log | 0 logged lines | — |
| 03_checks\smoke_test_2min_0344CT\allan_20261121T094433_532703Z.csv | Allan | 35 τ values, 0.04-12 s, NaN 0, τ increasing True | OK |
| 03_checks\smoke_test_2min_0344CT\imu_20261121T094433_532703Z.csv | raw | 3,002 rows, 0.033 h, max interval 40004 µs | OK; 2 all-zero accel rows |
| 04_snapshots\snapshot1_6.22h_0117PM\imu_20261121T125414_924465Z_snapshot.csv | raw | 559,978 rows, 6.222 h, max interval 40012 µs | OK |
| 04_snapshots\snapshot1_6.22h_0117PM\imu_20261121T125414_924465Z_snapshot_allan_20261121T191746_564814Z.csv | Allan | 42 τ values, 0.04-2240 s, NaN 0, τ increasing True | OK |
| 04_snapshots\snapshot2_8.64h_0342PM\imu_20261121T125414_924465Z_snapshot.csv | raw | 777,688 rows, 8.641 h, max interval 40012 µs | OK |
| 04_snapshots\snapshot2_8.64h_0342PM\imu_20261121T125414_924465Z_snapshot_allan_20261121T214258_080870Z.csv | Allan | 42 τ values, 0.04-3111 s, NaN 0, τ increasing True | OK |
| 05_run2_in_progress\PARTIAL_run2_imu_20261122T015750_501187Z.csv | raw | 20,799 rows, 0.231 h, max interval 40004 µs | OK |

## Capture log malformed-line counts

- `02_early_run_2.25h_clean\early_run_run24h_20261121T100626Z.log`: Skipped 0 malformed serial lines. Log: C:\Users\vardh\OneDrive\Documents\HoneywellEKFS\allan_recordings\imu_20
- `03_checks\launcher_check_2min_0403CT\check2min_20261121T100336Z.log`: Skipped 0 malformed serial lines. Log: C:\Users\vardh\OneDrive\Documents\HoneywellEKFS\allan_recordings\imu_20

## Problems

None.
