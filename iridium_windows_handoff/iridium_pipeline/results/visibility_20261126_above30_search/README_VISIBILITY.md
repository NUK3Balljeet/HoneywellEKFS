# Next three-satellite overlap above 30 degrees

Known site: 44.98737 N, -93.23177 longitude, 279 m WGS84 ellipsoidal height. Input: the new local `tle11_26_26` catalog, copied to [input_tle11_26_26.csv](input_tle11_26_26.csv). All local times below are Central Standard Time, UTC-06:00.

The next modeled interval with **three satellites simultaneously above 30 degrees** is **tonight, November 26, 2026, approximately 10:00:33–10:01:07 PM CST**, lasting **34 seconds**. The corresponding UTC interval is November 27, 04:00:33–04:01:07 UTC.

At 10:00:50 PM CST:

| NORAD | Name | Predicted elevation |
|---|---|---:|
| 43249 | IRIDIUM 144 | 39.9 degrees |
| 43480 | IRIDIUM 147 | 32.5 degrees |
| 43482 | IRIDIUM 162 | 32.3 degrees |

All three are above 10 degrees together from approximately **9:57:35 to 10:04:05 PM** (five-second sampling). Start a recording several minutes earlier, such as around **9:50 PM**, to collect identity/calibration evidence before the brief high-elevation overlap. Three above 30 degrees does not guarantee usable IRA packets, calibrated offsets or position accuracy; the live code does not require 30-degree elevation for calibration.

## Search and verification

A first search covered November 26, 10:46 AM through November 27, 10:46 AM CST at five-second steps, using all 80 catalog objects. It found one sampled three-above-30 interval. The entire period from November 26, 10:46 AM to 10:03 PM was then searched at one-second steps, establishing the first interval and refining its boundaries to 10:00:33–10:01:07 PM. The earlier morning search had no three-above-20 interval through 11:30 AM, so also rules out a missed above-30 interval between the original request and the 10:46 AM search start.

An independent invocation of the existing `orbit_pipeline.exe` at 10:00:50 PM reproduces exactly the same three satellites and elevations: [crosscheck_220050/satellite_trajectories.csv](crosscheck_220050/satellite_trajectories.csv).

Detailed windows, individual passes, count traces and assumptions are under [one_second_before_first_window](one_second_before_first_window/) and [first_24h](first_24h/). The standalone C++ planner source is copied here; [provenance_sha256.csv](provenance_sha256.csv) records input, source and executable hashes. Computation used below-normal process priority while the existing capture continued.

The search uses shared SGP4 and coordinate/frame calculations with explicit approximate Earth orientation: UT1=UTC, zero polar motion/LOD. One-second sampling resolution is not a certified one-second prediction accuracy. No terrain, antenna pattern or transmitter schedule is included. No production settings, original recordings or shared DSP/orbit/EKF algorithms were modified, and no new recording was started.
