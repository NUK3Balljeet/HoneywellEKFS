# Stage 9.1 — October RF provenance

2026-11-17. Evidence labels: **verified bytes/drawing** means directly checked content; **documented** means stated by an archived author; **corroborated hypothesis** means multiple compatible observations without acquisition authentication; **missing** means not recovered from the inspected local evidence.

## Recording identities

| Source | Verified contents | Association status |
|---|---|---|
| Fall `003.zip`, `Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq` | 1,440,000,000 bytes; SHA256 `d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1`; complete streaming read and CRC verification | Strongly corroborated input to the five-minute historical figure, under explicit packing/rate/carrier hypotheses |
| Fall `001.zip`, `.../Tyson/Data/capture_ira.iq` | 144,000,000 bytes; SHA256 `a6bd57e580e1e873231b6ad522197c21dfa7972609681f816f7e667eae4ea4a3` | Separate unknown-time short capture; not the first 30 s of five-minute recording |
| Root `capture_ira_10min-002.iq` | 2,880,000,000 bytes; SHA256 `48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae` | Separate ten-minute capture hypothesis; not established as input to the 300-second 43931 figure |
| Fall `001.zip`, `.../gr_iridium/5min.parsed` | 331 physical lines /330 numeric rows; 128 Hz frequency lattice | 41 joint candidate matches to48 plotted times/frequencies; a different numerical estimator/decoder path |
| Fall `003.zip`, `.../gr_iridium/10min.parsed` | 621 lines /620 numeric rows; IDs 65, 72, 99 plus invalid 0 | Separate ten-minute path, not merged with the 43931 fit |
| Three Fall raw MATs | `complex_signal` only; 2025 creation headers | Legacy data; no demonstrated October 30 association |

The first 144,000,000 bytes of the five-minute IQ hash to `2bb673d6a4c272b8b87aaaabf1e1b03d0d2ed53d8d3317d98b461d429c00000f`, differing from the full short-file hash. Thus the short file is not a byte-identical five-minute prefix. `Tyson/Iridium140.pdf` pp1–2 describes unknown acquisition time, an arbitrary October 15 prediction and a decoder example on `capture_ira.iq`, including assumed Fs/center and a2020 identity map. These records cannot anchor the October 30 five-minute comparison.

## Capture settings and UTC

Primary document: Fall `001.zip!Honeywell 2026 Fall /Tyson/Data/5 and 10 minute recording info.docx`, `word/document.xml`; searchable text is indexed in the final archive scan.

| Field | Five-minute | Ten-minute | Status |
|---|---|---|---|
| Written start | October 30, 2026 18:59 | October 30, 2026 19:41 | Documented, minute precision; timezone/start seconds absent |
| Receiver coordinates | 44.987777,-93.234399 deg | 44.987374,-93.231784 deg | Documented; survey/datum/error unknown |
| RF tuner | 1,625,800,000 Hz | Same | Documented setting, not transmitter carrier or LO calibration |
| Fs | 2,400,000 | Same | Documented setting; actual clock rate unknown |
| Gain | 40 dB | Same | Documented setting; stages/AGC unknown |
| Analyst height | Not specifically assigned to five-minute entry | Note says250 m used for decodes, Google approximately253 m | Datum/antenna phase center unknown |
| Analyst fractional UTC | Missing | Note says used2026-10-31T00:41:06.203 after DST concern | Analyst choice, no hardware timing provenance |

If the written starts use Minneapolis civil time (America/Chicago), October 30 was UTC-05:00, giving a **five-minute start hypothesis of2026-10-30T23:59 UTC** and ten-minute start hypothesis ofOctober 31T00:41 UTC. These are conditional conversions, not certified reception timestamps. The ten-minute06.203 s cannot be transferred to the five-minute recording.

`Tyson/10_30_2026_NewCapture/predicted_SAT_overhead_10-30-2026.pdf` p3 pairs local18:59:30 with displayed23:59:30 UTC and names IRIDIUM 126/167; p4 pairs19:00:25 with October 31T00:00:25 UTC and names126/167/132. This corroborates the intended local-to-UTC convention. It does not prove the receiver's first-sample UTC, sample continuity, source TLEs or received identity. No epoch is inferred from ZIP export times or November 4 PDF creation times.

## Observation chain

| Link | Evidence | Assessment |
|---|---|---|
| Original five-minute IQ bytes -> candidate complex samples | Size/byte distribution and previous start/middle/end spectral checks; current48 bounded probes | I+jQ uint8 at 2.4 Msps strongly supported, still missing producer encoding/clock declaration |
| Complex samples -> burst detection | Current spectrograms show a narrow prefix followed by modulation at selected figure times | Corroborated physical burst presence; an independent full-record detector was not recovered or run |
| Burst -> precise frequency | Nils comparison/decoder figures and companion phase-frequency screenshots; new prefix regressions track plotted frequencies | Original algorithm absent; new estimator produces candidate RF frequencies with demonstrated window sensitivity |
| Estimated RF -> nominal channel | Companion screenshot field `nominal_channel7_offset_hz`; repeated arithmetic yields 1,626,270,833.333333 Hz | Documented companion reference; same original carrier configuration for Nils fit remains a hypothesis |
| Burst -> decoded protocol ID | Ordinary log has 24 unflagged SAT 67 candidates; Nils p1 reports 48 of52 decodes as67; p3 labels67/IRIDIUM 167 | Two decoder paths, differing counts; no raw bits/FEC records for all 48 selected bursts |
| Protocol ID -> spacecraft/NORAD | Nils p3 labels SAT 67/IRIDIUM 167; comparison labels NORAD 43931 | Analyst mapping recovered; independent time-dependent mapping not supplied |
| Relative times -> common sample timeline | 41 joint log candidates within 5 ms and 1 kHz of figure-derived RF hypothesis; candidate median log-minus-figure delay 2.5587 ms | Strong recording correspondence; timestamp event/latency not verified |
| Sample timeline -> UTC | Acquisition note and scenario screenshots above | Minute-level hypothesis; first-sample UTC and clock uncertainty missing |
| UTC + original orbit -> satellite state | Plotted prediction and named scenario objects | Original TLE/epoch/EOP/config missing; no October SGP4 recomputation possible |
| Satellite state + confirmed carrier -> predicted Doppler | Orange fitted curve recoverable numerically | Plot available; executable model and original unfitted values missing |
| Measured/predicted -> residual and fit | 48 upper/lower vector series, -7 Hz/-0.1 s labels | Residual geometry/RMS verified; fit objective/lag convention unverified |

The joint log thresholds are new diagnostic criteria: absolute time difference<5 ms and RF difference<1000 Hz using the companion carrier hypothesis. They are not the original selection mask. Of 48 figure points, 44 have some ordinary log row within 5 ms; 41 also meet the RF criterion. Their frequency differences have 155.95 Hz RMS, and the ordinary log retains its 128 Hz lattice. Decoder errors, absent rows and different time definitions explain why candidate matches must stay conditional. The 2.56 ms correspondence is not the reported -0.1 s orbital-fit lag.

## Channel and identity evidence

`Tyson/Data/Decoded Signal Results.pptx` embeds raster terminal/plot results. Slide6 uses `ppt/media/image8.png`, a screenshot of `decoded_ira_cleaner_review.csv`; slide12 uses `image9.png` for the ten-minute CSV. Files with these names are not present as standalone tables or attachments. Slide-to-media relationships were inspected; the media contain the data visually, with no embedded workbook.

Two readable five-minute screenshot rows independently imply the same numerical channel 7 reference:

```text
received RF 1626236738 Hz - printed offset(-34095.333333333336 Hz)
    =1626270833.3333333 Hz
received RF 1626302948 Hz - printed offset 32114.666666666664 Hz
    =1626270833.3333333 Hz
```

These manually read values are recorded with screenshot provenance in [screenshot_carrier_evidence.json](docs/october_doppler_recovery/screenshot_carrier_evidence.json). They establish a reference used by that companion analysis, not a universal channel-number convention or hardware calibration. The numerical field says received-minus-nominal, agreeing with our ES-EKF sign convention. The Spring Python's240-channel indexing and nominal-minus-received convention are a separate implementation and were not used here.

The companion plots show changing counts as quality/carrier hypotheses change (for example44 ID67 demodulated header candidates,36 after a precise-frequency stage,35 in another accepted-hypothesis plot). Nils' 52 decoded samples and the 48 comparison points are a separate decoder path. `DecodeComparision.pdf` p1 explicitly requests another team's five-minute log for comparison. This supports preserving the separate branches instead of forcing all counts to agree.

Recovered identity chain is therefore an **archived analyst assertion**:

```text
protocol SAT 67 -> named IRIDIUM 167 -> NORAD 43931
```

It is not obtained by adding100 to an internal identifier or consulting the Spring map as if it were protocol documentation. A valid independent association needs original corrected bits/error records and a dated mapping, with additional decoded geometric/operational evidence. IRA ground/beam positions must not be substituted for spacecraft ephemerides.

## Original orbital information required

No October 30 raw TLE or equivalent full GP record was found in any local archive, attachment, numerical workspace or project XML cache. Saved Spring orbital JSON/MAT/CSV families have March 9 or April 26–27 epochs. Existing November fixtures and prior retrieval attempts elsewhere in the workspace are separate validation material and were not substituted.

For an independent October reconstruction obtain **NORAD 43931 orbital elements contemporaneous with the five-minute capture**, ideally the latest set preceding the certified start. Current timing hypothesis spans2026-10-30T23:59 through2026-10-31T00:04 UTC; exact start seconds remain unresolved. Request archival history around October 29–31 so epoch selection, element age and adjacent-set sensitivity can be checked. For the analyst's exact result obtain the **specific original element set actually used**, not merely any plausible October set. A November 4 figure export does not reveal whether the author retrieved fresh or archived elements.

Required orbital evidence: original two 69-character TLE lines or complete GP record; NORAD/name; element epoch; BSTAR, derivatives and element-set metadata; source and retrieval timestamp; original file hash and selection logic. Verify catalog identity, line checksum/length/epoch conventions and full parameter preservation. Compare independently archived copies where possible and retain adjacent historical sets to assess sensitivity. Record the original propagator constants, TEME-to-ECEF transformation, EOP/leap inputs, UTC handling, observer height/datum, f0, sign and all corrections. If companion identities126/132 are used to resolve ambiguity, recover their October elements too; their source must remain separate from43931.

No download was attempted. If historical data must be requested externally, preserve the retrieval response and its source/purpose as new evidence; do not overwrite originals or relabel a newer element set as October.

## Admission status

All48 vector-derived records and all 48 new IQ candidates are explicitly excluded from navigation admission. Their missing UTC, validated identity/channel, oscillator/transmitter calibration and covariance cannot be filled by plotting agreement. The existing 17-state oscillator model, transmitter nuisance bank, archived frame/element policies, initialization acceptance and covariance handoff, duplicate handling and measurement gating remain intact.

The concrete next step is to obtain the original decoder/fitter artifacts from the authors identified by the archived Nils analysis and companion CSV screenshot, while using the recovered48 coordinates as a comparison fixture. In parallel, a separate documented prefix/burst estimator can be validated on the preserved IQ. Enabling real updates requires completing the [checklist](docs/october_doppler_recovery/MISSING_EVIDENCE_CHECKLIST.md), not changing the EKF.
