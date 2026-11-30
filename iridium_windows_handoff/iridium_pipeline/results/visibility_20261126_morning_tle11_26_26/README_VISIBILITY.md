# Morning visibility at the known test site — November 26, 2026

Computed from the new local `tle11_26_26` file (80 objects), using the existing shared C++ SGP4 and Earth-frame/coordinate code. Receiver: **44.98737 N, -93.23177 longitude, 279 m WGS84 ellipsoidal height**. All times below are **Central Standard Time, UTC-06:00**. The search covers 9:58 AM to 11:30 AM today. The copied input is [input_tle11_26_26.csv](input_tle11_26_26.csv); source/tool hashes are in [provenance_sha256.csv](provenance_sha256.csv).

The two best remaining opportunities before 11:30 AM, judged by the duration of at least three satellites above **10 degrees geometric elevation**, are:

| Three-or-more interval, CST | Duration | Maximum simultaneously above 10 degrees |
|---|---:|---:|
| **10:22:30–10:25:18 AM** | **2 min 48 s** | **4** |
| **10:28:38–10:32:35 AM** | **3 min 57 s** | **4** |

For the first window, the same three satellites 41917 / 43251 / 43928 overlap from **10:22:37 to 10:25:18** (2 min 41 s). A fourth, 43256, remains above 10 degrees until 10:23:20.

For the second window, the same three satellites 43251 / 43479 / 43928 overlap from **10:28:38 to 10:32:21** (3 min 43 s). Satellite 43253 rises above 10 degrees at 10:31:31, briefly giving four and maintaining a three-satellite count until 10:32:35.

Starting a recording around **10:15–10:18 AM**, continuing through **10:40–10:45 AM**, captures both principal windows and gives the receiver time to collect earlier identity/calibration observations. Visibility is not a promise of decoded IRA packets, usable Doppler, three qualified corrections or position convergence.

Other, shorter three-or-more windows above 10 degrees:

| Interval, CST | Duration |
|---|---:|
| 10:04:37–10:04:44 AM | 7 s |
| 10:13:32–10:14:02 AM | 30 s |
| 10:40:35–10:41:30 AM | 55 s |
| 10:59:06–11:00:10 AM | 64 s |
| 11:08:05–11:09:13 AM | 68 s |
| 11:17:23–11:18:26 AM | 63 s |
| 11:26:43–11:27:32 AM | 49 s |

The shortest overlaps offer little time for calibration. These are planning masks, not new software gates: the program's radio/calibration settings were not changed. There are additional three-or-more opportunities when including satellites below 10 degrees; see [three_or_more_windows.csv](three_or_more_windows.csv), which separately lists 0- and 10-degree masks. **No three-satellite interval above 20 degrees exists within the requested search.**

The third satellite in the first principal fixed trio, 41917, peaks at only about 16.70 degrees during its above-10-degree pass. In the second trio, 43479 peaks at about 13.52 degrees. An unobstructed low-elevation sky is relevant to those opportunities.

## Verification and limits

The standalone C++ planner evaluates every catalog satellite at one-second intervals, groups contiguous three-or-more visibility intervals, and separately intersects individual passes to verify fixed three-satellite overlaps. Satellite-set unions in the grouped windows CSV must not be interpreted as all being visible together. Numeric calculations and CSV generation are C++; no Python analysis or live RF capture was used.

An independent invocation of the existing `orbit_pipeline.exe` at **10:30:00 AM CST** matches the planner's above-10-degree set exactly: **43251 (28.18 degrees), 43479 (12.76 degrees), 43928 (26.28 degrees)**. The cross-check is retained under [crosscheck_1030](crosscheck_1030/).

Earth orientation is explicitly approximate (UT1=UTC, zero polar motion/LOD), matching the existing pipeline mode. The oldest absolute element age at search start is approximately 1.90 days. One-second sampling resolution is not certified one-second forecast accuracy. The model uses an unobstructed geometric horizon, with no terrain, buildings, antenna pattern or radio-transmission schedule. Operational reception and calibration must still be demonstrated by the recording.

Files: [visibility_counts.csv](visibility_counts.csv), [satellite_passes.csv](satellite_passes.csv), [fixed_triple_overlaps_above_10deg.csv](fixed_triple_overlaps_above_10deg.csv), [planning_assumptions.txt](planning_assumptions.txt). Standalone source: `windows_sdr/analysis_tools/plan_satellite_visibility.cpp`. No production settings, algorithms or original recordings were modified.
