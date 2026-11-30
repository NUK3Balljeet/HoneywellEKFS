# Missing satellite in the November 26 evening recording

Recording: `windows_live_20261126_222301_2301ee`, approximately
22:23:02.276–22:38:02.276 CST, November 26, 2026. Known site:
44.9028829 N, -94.2723412 longitude, WGS84 ellipsoidal height 279 m.
Predictions use the same saved local `tle11_26_26` catalog and shared SGP4/frame
calculations used in the earlier visibility plan. No settings were changed.

## The main three-satellite opportunity

The predicted **22:27:31–22:29:02 CST** interval had **41920, 43256 and 43928**
simultaneously above 20 degrees. The missing identified satellite was
**NORAD 43928, IRIDIUM 175**.

| NORAD | Confirmed IRA packets in that interval | Usable confirmed Channel 3 observations in that interval |
|---|---:|---:|
| 41920 | 6 | 20 |
| 43256 | 0 | 137 |
| 43928 | 0 | 0 |

43256 did not need a new IRA packet during this particular interval: its identity
and frequency track had already been seeded. Its first confirmed IRA was at
22:26:58.467, and its first usable Channel 3 observation was at 22:27:01.304.
The existing Channel 3 track continued throughout the opportunity.

At 22:28:02 the model elevations were approximately 53.6 degrees for 43256,
24.7 degrees for 41920, and 24.7 degrees for 43928. Across its complete pass,
43928 was predicted to peak at approximately 84.9 degrees. These are geometric
predictions, not measured signal strength or a guarantee of transmission.

## What the logs establish about why it was missing

No decoded IRA position was matched to 43928 during the entire recording. All
46 recorded decoded IRA packets had usable headers, and their decoded IDs were
112, 82, 17 and 6. The eligible position confirmations associated those IDs with
41920, 43256, 41925 and 43251 respectively; none established 43928.

Consequently there was **no known IRA-seeded identity/frequency track for
43928**, no confirmed Channel 3 measurements assigned to it, and no calibration
observations to qualify. It did not fail the 15-point/15-second or 10,000 Hz RMS
calibration limits: it never reached that processing stage.

During the main window, 157 passing-tone decisions were associated to the two
identified tracks, 13 were outside their prediction gates, and eight were in
measurement quality review. These rejected candidates do **not** carry a known
43928 identity, so they cannot be claimed as detections of the missing satellite.
Likewise, `UNSUPPORTED_TYPE_OR_IRA_DECODE_FAILED` combines multiple frame types
and cannot be counted as failed 43928 IRA decodes.

The original logs therefore locate the failure before identified tracking and
calibration. They do **not** isolate the physical cause among an absent/weak
signal, an antenna obstruction or pattern, satellite beam/transmission coverage,
or unsuccessful decoding of an otherwise present signal. This audit did not
re-demodulate the raw IQ or identify anonymous rejected bursts. The prior
suggestion that reception was the leading suspect remains a hypothesis about
the wider reception/decoding chain, not proof of weak RF or a tree obstruction.

## Later three-satellite window

At **22:34:18–22:34:38**, the predicted above-20-degree trio was
**41925, 43251 and 43928**. Only 41925 supplied identified observations in that
20-second interval (one IRA and five usable Channel 3 observations).

43928 was still unconfirmed. For 43251, decoded ID6 packets had been received
at 22:32:02, 22:35:14, 22:35:57 and 22:36:31, but each was logged as
`not_spacecraft_position` / `no_prior_usable_spacecraft_position`. They did not
provide an eligible spacecraft position to establish its orbit identity.
The first eligible position confirmed ID6 as 43251 at approximately
**22:36:36**, after this window; its first usable confirmed Channel 3 observation
was at approximately **22:36:57.822**. The later mapping is explanatory only;
the earlier packets were not retroactively used for calibration.

Thus this later window had an additional, explicit identity-eligibility issue
for 43251. It was not simply three confirmed tracks rejected by calibration.

## Catalog status check

The CelesTrak SATCAT response downloaded during this audit lists 43928 as
`OPS_STATUS_CODE="+"` (operational); see `celestrak_satcat_43928.json`.
This catalog status does not establish instantaneous IRA/L-band transmission
or beam coverage during the recording. No operator telemetry was available.
It would be unsupported to declare this particular satellite a silent spare.

Sources:

- [CelesTrak record for 43928](https://celestrak.org/satcat/records.php?CATNR=43928&FORMAT=JSON)
- [CelesTrak operational status definitions](https://celestrak.org/satcat/status.php)

## Validation and evidence

The full 900 seconds were saved: 1,821,600,000 complex samples and
3,643,200,000 raw CU8 bytes. Capture logs report interrupted=0, async_result=0,
and no acquisition error. Sample continuity and absolute UTC remain unproven;
times here use the recording's saved UTC model.

The existing C++ overlap/calibration audit reproduced all **632** original
qualification decisions, counts and RMS values, and confirmed no startup
freeze. Maximum recent confirmed RF tracks=2, maximum recent confirmed Channel
3 tracks=2, maximum qualified calibrations=2, and no literal logged three-ID IQ
interval overlap. Counts use an explicit 30-second reporting convention;
qualification was checked at every original decision opportunity.

- `predicted_window_reception.csv`: original-window evidence counts.
- `predicted_window_association_statuses.csv`: candidate gate outcomes;
  rejected tones retain unknown physical identities.
- `predicted_window_frame_results.csv`: decoder results without satellite claims.
- `decoded_IRA_totals.csv`: all decoded IDs and header usability.
- `prior_unconfirmed_IRA.csv`: original unconfirmed packets and later mapping
  explicitly separated from their causal status at reception.
- `satellite_summary.csv`, `qualified_intervals.csv`, `validation.txt`:
  complete-recording track/qualification audit.
- `provenance_sha256.csv`: original sidecars, local TLE, visibility-window
  inputs, new standalone analysis source/executables and downloaded SATCAT.
  Raw IQ size was checked; the multi-GB file was not hashed or re-demodulated.

Only new analysis tools/results were written. Original recording, active INIs,
shared C++ DSP/orbit/EKF math, and Linux/Pi support were not modified.
