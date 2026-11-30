# Globe animations in the prediction operation

The existing `visualization/globe_template.html` is now populated automatically
by the satellite prediction renderer for both horizons and each ranked window.
The initial screenshot was consistent with opening the unpopulated template:
its `__DATA__` token is not a JSON trajectory payload. Raw template pages now
display an explanatory notice; generated pages hide it after parsing their data.

## Scientific export

New C++ exports retain all catalog objects for the full horizons, and the union
of objects above the horizon at scientific sample times for each best window.
Every exported trajectory includes both display endpoints. These display-only
endpoints do not change the half-open coverage intervals or ranking durations.
Receiver ECEF is computed by the existing WGS84 transform. Positions use the
shared SGP4/TEME/ECEF implementation; geometric Doppler calls the existing
predictDoppler model at1626270833.3333333Hz with zero receiver and transmitter
frequency terms. No physical frequency calibration is implied.

The existing 5-second visibility/ranking samples are unchanged. Globe overview
data use animation_step_s; best-window data use best_animation_step_s. Python
only scales/rounds drawing units and embeds exported values. Full precision
stays in CSV. The template interpolates drawing states and steps the C++ count
readouts; no JavaScript orbital propagation is performed.

## Executed validation

- Native Windows prediction and test builds succeeded without warnings.
- VisibilityPrediction, OrbitPipeline and Channel3Tracker passed after the C++
  globe exporter was added. The visibility test was then strengthened with
  clustered synthetic passes to ensure ranked-window export checks actually
  execute; that strengthened test passed too.
- New numerical assertions check full catalog counts, both horizon endpoints,
  exact24h globe-prefix agreement with72h, best-window endpoints, exported ECEF
  against the shared orbit model, and Doppler against the shared measurement
  equation. Existing visibility/ranking tests still pass.
- The real latest-TLE default run completed:
  `satellite_prediction/results/11_29_26_12_07_pm/index.html`.
  It contains14 globe and14 sky animations, both report horizons, all tables and
  graphs. The overview globe files contain80 catalog objects each. Full run
  size is approximately197MiB, including full-precision CSVs; the72h globe HTML
  is approximately33MiB. Existing completed forecasts were not overwritten.
- `check_globe_presentation.py` checks31 HTML documents and all local links,
  validates forecast labels/no decoded IDs/no packet events, embedded endpoints,
  absence of external script/fetch dependencies, and7623 sampled values against
  the C++ CSV sources (including documented rendering-unit conversions).
  See `data_check.txt`.
- Headless Edge checks passed for the24h globe,72h globe, a best-window globe,
  and a synthetic original-recorded-mode fixture. Checks cover initialization,
  actual Earth pixels, endpoint/midpoint seeking and exported states, pause,
  restart, playback advance, zoom, receiver-view reset, far-side ellipsoid
  occlusion, the below-horizon toggle, count readouts and overlap bars.
  See `browser_results.json`, `browser_verification_final_dom.html` and
  `globe_preview.png`.
- The first browser harness used absolute synthetic frame timestamps which
  could precede the browser's existing animation clock after loading the large
  three-day page. The corrected harness advances from that clock; no animation
  implementation change was needed for this harness issue.
- Linux shell runner syntax passed Git Bash `bash -n`. Linux/Pi execution was
  not performed.
- All37 shared DSP/orbit/EKF core hashes match the prior baseline;
  `shared_math_integrity.csv` records them. Existing recordings, live/EKF
  settings and numerical kernels were not changed.

The template retains legacy recorded-data controls/diagnostics. Forecast mode
uses catalog labels and predicted-overlap bars, keeps the sidebar bounded,
hides below-horizon objects by default, and draws bounded nearby trail segments
instead of all three days of orbits. Assets are the existing Natural Earth
coastline and canvas template; generated pages remain fully offline.
