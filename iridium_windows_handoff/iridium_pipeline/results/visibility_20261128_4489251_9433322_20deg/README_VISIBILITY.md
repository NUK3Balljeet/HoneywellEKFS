# Remaining November 28 three-satellite opportunities

Requested location: **44.89251 N, -94.33322 longitude**. Assumed height:
279 m WGS84 ellipsoidal height, retained solely for this forecast. All local
times are **November 28, 2026, CST (UTC-06:00)**.

The remaining-day search covers 16:05 through midnight at one-second steps,
using the latest local `tle11_28_26` file (80 catalog objects). These are
geometrically visible catalog satellites, not confirmed transmitting or received
tracks. No terrain, antenna pattern, foliage or transmitter schedule is modeled.

| Three simultaneously above 20 degrees | Duration | NORAD IDs |
|---|---:|---|
| 21:40:00–21:41:06 | 66 s | 41922, 42810, 43253 |
| **21:43:43–21:46:23** | **160 s** | **41923, 42810, 43258** |
| 22:15:46–22:16:59 | 73 s | 41917, 43257, 43482 |

The middle window is preferred for its longer above-20-degree overlap and highest
minimum elevation among the three satellites. Its above-30-degree subset is
**21:44:53–21:45:12** (19 s), computed in the companion
`visibility_20261128_4489251_9433322_30deg` result directory.

At **21:45:02**, the shared orbit pipeline cross-check gives:

| NORAD | Name | Elevation |
|---|---|---:|
| 41923 | IRIDIUM 114 | 34.3307 degrees |
| 42810 | IRIDIUM 124 | 31.4869 degrees |
| 43258 | IRIDIUM 143 | 31.5777 degrees |

Recommended capture: approximately **21:35–22:05**, allowing evidence acquisition
before both the 21:40 and 21:43 windows. Reception, identity confirmation and
calibration qualification are still required. A 19-second high-elevation subset
is not itself a guarantee of completing calibration.

`crosscheck_214502/satellite_trajectories.csv` reproduces the peak-time geometry
using the existing production orbit-pipeline executable independently of the
standalone planner invocation. `provenance_sha256.csv` records input TLE,
planner source and executable hashes; `input_tle11_28_26.csv` preserves the input.

Explicit approximate Earth orientation: UT1=UTC, zero polar motion and LOD.
One-second sampling is boundary resolution, not certified one-second forecast
accuracy. See `planning_assumptions.txt` for element ages and other assumptions.
All science remains C++. No recording was started and no live settings were
changed. Before a known-site calibration recording at this new location, its
calibration coordinates and height must be configured to the actual antenna site.
