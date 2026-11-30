Allan variance result files (BNO055, AMG mode), 21-22 Nov 2026. Times are CT.

Each dataset has three files:
  *_allan.csv        one row per averaging time tau_s. Columns: overlapping_pairs,
                     ax/ay/az_adev_m_s2 (m/s^2), gx/gy/gz_adev_rad_s (rad/s),
                     and the matching Allan variances (*_avar_*).
  *_summary.txt      slopes, ARW/VRW (ADEV at 1 s x 60), bias instability (min ADEV / 0.664,
                     flagged UPPER BOUND if the curve is still falling), rate random walk if
                     visible, 4-block stationarity.
  *_adev_curves.png  log-log plot: gyro in deg/h, accel in ug.

Datasets:
  run1_clean_          Run 1, 0-8.11 h (7:04 AM-3:11 PM Nov 21). REFERENCE result.
  run1_full_           Run 1, full 10.76 h (includes the 3:11 PM bump and end-of-run handling).
  early_               Failed 4:16 AM run, clean first 2.25 h (contains a 6:16 AM bump).
  run2_                Run 2, new location, 8:07-9:52 PM Nov 21, 1.75 h (stopped when the lid closed).
  run3_partial_3.10h_  Run 3 snapshot at 1:25 AM Nov 22 (3.10 h). Still recording; not final.

Full data, raw CSVs and checksums:
  HoneywellEKFS\allan_export_20261122T022141Z\ and the matching .zip.
