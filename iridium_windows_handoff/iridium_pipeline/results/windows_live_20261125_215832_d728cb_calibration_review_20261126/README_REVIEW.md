# Recording covering November 25, 2026, 10:08 PM CST

Matching recording: `windows_live_20261125_215832_d728cb`. Sample-zero UTC anchor is 2026-11-26 03:58:34.836026078 UTC, approximately 9:58:34.836 PM CST. This is the earlier recording, not the later 10:20 PM recording previously analyzed. Its saved startup settings required two recent calibrated satellites, two eligible IRA position packets for identity and training/holdout RMS <=100 Hz. Later changes to 2000/10000 Hz, three-satellite startup and one-IRA identity do not describe the settings active in this archived run.

## What actually prevented navigation

Only NORAD 41918 and 41919 achieved confirmed identities and produced exported calibration observations.

| Satellite | Exported calibration observations | Failure |
|---|---:|---|
| 41918 | 8 | Never reached 30 calibration points. First usable point at 19.104 s, last at 138.446 s. |
| 41919, IRIDIUM 109 | 392 | Training/validation frequency residuals repeatedly exceeded the active 100 Hz limit. |

No original calibration row has status `QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST`. Of 400 calibration rows, 37 report waiting for sufficient points/span and 363 report `REJECTED_NONCONSTANT_OR_NOISY_EFFECTIVE_OFFSET`. The latest status was qualified=0/2, with zero accepted Doppler/navigation updates.

Immediately before 10:08 PM, the latest calibration result is at sample time 563.963222 s: 41919 has 61 training and 27 holdout points, training RMS **437.726970 Hz**, holdout RMS **523.634278 Hz**. Both exceed 100 Hz. At the end of the run its corresponding values are approximately 455.113 and 494.238 Hz.

[Original calibration values and rejection RMS graph](calibration_rejection_evidence.png)

The apparent effective-offset values assigned to 41919 visibly form two branches, rather than a single stable correction. One stays near 9.1-9.4 kHz while another rises toward approximately 13.5 kHz and later falls below the other branch. This is a direct plot of the original C++ values, not a new fitted correction. A constant satellite correction cannot reconcile both branches. Frequency-association contamination, another signal assigned to the same ID, or measurement/model errors need investigation; the plot alone does not establish which branch belongs to which physical transmitter or prove an oscillator fault. The active consistency check rejected this mixed data.

## Visibility is different from decoded/calibratable tracks

Recomputed at **2026-11-26T04:08:00Z** (November 25, 10:08 PM CST), using the recording's actual `tle11_24_26` snapshot, declared receiver site 44.98737,-93.23177,279 m, and the existing C++ SGP4/frame/Doppler implementation:

| NORAD | Name | Predicted elevation |
|---|---|---:|
| 41917 | IRIDIUM 106 | 3.43 degrees |
| 41919 | IRIDIUM 109 | 23.14 degrees |
| 42810 | IRIDIUM 124 | 31.43 degrees |
| 43072 | IRIDIUM 116 | 2.79 degrees |
| 43255 | IRIDIUM 148 | 27.27 degrees |
| 43257 | IRIDIUM 150 | 4.14 degrees |

This reproduces **six above the geometric horizon and three above 10 degrees**, not exactly four under either cutoff. The earlier four-satellite statement cannot be reproduced with these inputs and cutoffs. Approximate Earth orientation and archived orbital elements were explicitly used, not a fresh catalog or hardware-measured satellite states. A count depends on epoch, site, catalog and elevation cutoff; it must not be presented as the number of usable radio tracks.

Of the three satellites above 10 degrees, only 41919 has a confirmed decoded track in this recording. There are no eligible matched IRA position packets for 42810 or 43255 in the saved seed log. Unidentified tones cannot be assigned to those predicted satellites merely because they are overhead. The logs cannot distinguish all reasons for absent eligible packets, including RF reception, antenna pattern/placement, transmission availability and decoder losses.

The association log also records passing-tone candidates rejected before calibration: 136 outside the frequency prediction gate, 110 out of order, 13 exceeding the frequency-rate gate, five with no active IRA seed, and four still awaiting radio continuity. Another 401 received IRA-seeded frequency association; 400 reached the confirmed calibration export. These precomputed log classifications identify software eligibility gates, not the physical satellite identities of rejected tones. They do not justify retroactively assigning those tones to visible satellites.

Both satellites that did supply calibration data had already met the historical two-IRA identity requirement. The recent one-IRA change does not by itself repair this run's inconsistent 41919 frequency branches. Raising the RMS threshold would admit a less consistent fit if the other requirements were met; it would not repair the association/model discrepancy.

## Scope and provenance

Source files were read from the original recording: `capture.log`, `capture.metadata.json`, `test_assumptions.txt`, `ira_seed_events.csv`, `channel3_measurements.csv`, `channel3_doppler_observations.csv`, `transmitter_calibration_observations.csv` and `live_status.csv`. RMS values and classification fields were calculated by the original C++ recorder. The new figure only plots those values. Orbital visibility was generated by the existing C++ `orbit_pipeline.exe`; its 80-satellite trajectory snapshot and assumptions are retained under [visibility_2208](visibility_2208/).

The run ended with interrupted=1 and no capture error. It recorded no processing-queue failure or sample-clock-monitor fault; persistent delivery disagreement ended at approximately 10.556 ms, below its 100 ms engineering guard. This does not certify physical sample continuity or absolute UTC. The host's absolute UTC accuracy was explicitly unverified.

No original recording, production source, live setting or previous analysis was changed. No live capture was started.
