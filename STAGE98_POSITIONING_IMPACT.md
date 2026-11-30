# Stage 9.8 — Positioning impact and hardware decision

**500m positioning remains NOT DEMONSTRATED. The RTL-SDR V3 is not ruled out physically, but software-only recovery from these recordings cannot resolve the missing time/frequency evidence.** Receiver, transmitter and estimator contributions cannot be uniquely apportioned with the current observations.

No independently measured October correction exists, so the admissible corrected observations equal the original Stage9.7 observations. All six M0/M1/M2 exact-orbit residuals were reproduced, and nuisance-projected position and augmented sample-clock Jacobians were recalculated. The primary blind global experiments are not rerun on identical inputs: their frozen multistart results remain applicable. New±0.5/1/2ppm local sensitivity fits are explicitly hypothetical. Neither receiver truth nor heldout error selects corrections or models. Sessions retain separate clocks and positions.

|Primary frozen candidate|Five-minute M1|Ten-minute M2|
|---|---:|---:|
|Latitude deg|38.9352004|44.9121749|
|Longitude deg|−93.9174831|−93.5178779|
|Ellipsoid height m|10000, bound|10000, bound|
|Chronological heldout RMS Hz|14.4053|21.8338|
|Distance from nominal withheld reference|675.65km|24.11km|
|Calibrated position uncertainty|Unavailable|Unavailable|

The nominal reference has no certified uncertainty/antenna height; these distances are evaluation comparisons, not certified accuracy. They were already evaluated only after Stage9.7 freezing and do not feed this stage's analysis. No new position is claimed.

Nuisance-projected position singular values (Hz/km) remain:

|Session|M0|M1|M2|
|---|---|---|---|
|Five-minute|13.70,0.0642,0.000445|10.64,0.0314,0.0000231|10.31,0.0240,0.00000886|
|Ten-minute|9.86,3.99,0.01246|4.09,1.456,0.004228|1.244,1.153,0.003561|

These project UTC and frequency nuisance columns from the ECEF-position Jacobian under numerical unit-Hz weights. Rank alone is insufficient: the weakest directions respond poorly, and independent satellite trends remove more position information. Ten-minute full scaled rank10/10 does not imply useful calibrated accuracy. Five-minute M1/M2 ranks6/7 and7/8 show additional numerical degeneracy at the declared relative threshold. No covariance ellipsoid is defensible without measured noise, clock/height evidence and model validation.

The key obstacles are missing first-sample UTC/continuity evidence; clock/transmitter gauge freedom; sparse/non-overlapping satellite histories (only two ID71 packets, ten-minute late holdout only ID65); weak geometry after nuisance projection; extraction biases larger than conditional fit errors; and unsurveyed antenna height. The V3 TCXO specification does not remove those obstacles. Hypothetical common±2ppm correction barely changes residuals because free intercepts absorb it. Correcting a constant oscillator offset is therefore insufficient evidence of progress toward500m.

The raw-byte audit adds a capture-chain concern: most stored I/Q values occupy only a few codes. Capture gain/scaling/requantization must be characterized before blaming the TCXO for extraction errors. The relative contribution of that effect remains unknown without an independent reference recording.

## Hardware decision

|Option|Technical benefit|Remaining limitation|Complexity/cost basis|Recommendation|
|---|---|---|---|---|
|A: existing V3, software alone|Better logging, estimation, floating-point corrections|No independent reference or native sample UTC; cannot calibrate from ambiguous satellite fits alone|Uses owned receiver; software/validation effort and access to reference equipment still required|Retain for development; do not accept as demonstrated500m solution|
|B: V3 plus independently characterized RF/time reference system|Recorded known tones and UTC-coded markers can independently measure effective LO/Fs/time without clock-pad changes|RF path/marker calibration, losses, dynamic drift and calibration transfer must be proven; optional CLK modification still lacks native timestamps|Generator/time source, coupler/attenuators, temperature logger and survey; borrowing equipment may reduce purchase cost; integration/metrology effort substantial|Recommended next controlled experiment before committing to a receiver replacement|
|C: SDR with native external reference and hardware timestamps|Cleaner traceable frequency/time interface and first-sample/overrun evidence when properly configured|Still needs verified reference lock/latency, transmitter/error models, suitable satellite geometry, survey and repeat validation|New receiver plus compatible references/accessories/software integration; obtain quotes for the complete system|Preferred deployment architecture if B cannot validate timing/continuity or its integration burden outweighs replacement|

No purchase prices, achieved accuracy or drift performance are invented. Native reference/time capabilities must be verified on the selected product and operating mode; accepting10MHz alone does not imply PPS timestamps. A GNSS-disciplined laboratory reference can establish calibration/evaluation independently without using GNSS position in the blind solver. If operational GNSS-denied conditions also preclude a live GNSS time/frequency source, test the actual alternative reference/holdover performance over the intended outage; do not assume a live GNSSDO is an operational solution.

Minimum next evidence: characterized two-tone/clock-marker recordings with independent UTC and measured delay, transport continuity evidence, survey with antenna ellipsoid height, and overlapping diverse-plane satellite passes on independent repeat sessions. Simultaneous IMU is optional for static characterization but will require shared verified timing for dynamic EKF fusion. No October/November data were merged.

Reproduce the read-only analysis with `python -B tools/run_stage98_rtlsdr.py --output docs/stage98_NEW`. Original large IQ remains in place and is streamed; the5-minute file is read inside its ZIP. Outputs are in `docs/stage98/`; prior timing/frequency/observability plots under `docs/stage97_*` remain applicable because admitted data did not change. See the new IQ/clock plot, coordinate-step table and correction-comparison CSV. **422 tests passed**, including14 new calibration/continuity checks. Regression and source/preservation manifests accompany the release. No production measurements were admitted, and all60 prior input/navigation/firmware hashes plus both full IQ hashes passed preservation checks.

Full-suite command: `python -B -c "import sys,unittest; sys.path[:0]=['.audit_dependencies','src','tools']; r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests')); sys.exit(not r.wasSuccessful())"`. Preserve its log as `regression_tests.txt` in the analysis output directory, then run `python -B tools/finalize_stage98.py --output docs/stage98_NEW` to generate templates, final plots and preservation manifest.
