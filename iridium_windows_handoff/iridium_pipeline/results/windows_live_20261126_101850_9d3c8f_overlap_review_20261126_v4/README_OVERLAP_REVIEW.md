# Reception overlap and EKF startup review

Recording: `windows_live_20261126_101850_9d3c8f`, November 26, 2026,
approximately **10:18:51.697–10:48:51.697 AM CST**. All times below are CST.

**The identified reception logs contain no interval with three or more recently
received satellites. At most two qualified calibrations were available together.
The three-satellite startup condition therefore never passed, and no EKF
navigation updates occurred.** Eight identities were confirmed over the complete
recording; they were not eight simultaneous received tracks.

![Recorded reception and qualification](received_tracks_and_calibration.png)

## What was checked

- Original usable-header IRA seed events, their causal identity confirmation,
  original Channel 3 observations, and original sample intervals were inspected.
  Earlier unidentified packets were not retrospectively assigned satellite IDs.
- Exact reception-event/expiry sweeps found a maximum of two distinct decoded
  IDs, two confirmed NORAD identities, and two confirmed Channel 3 tracks with
  evidence received within the preceding 30 seconds. This is an explicit
  reporting convention, not a claim of continuous transmission or continuous RF.
- Literal intersections of the logged IRA burst and confirmed Channel 3 sample
  spans also contained no three-identity overlap. This test concerns the logged
  intervals; it is not a new demodulation of every sample of raw IQ.
- Production C++ calibration was replayed with this recording's saved site,
  oscillator values, and policy. All **1,559** original observation decisions,
  training/holdout counts, and training/holdout RMS values matched (RMS tolerance
  0.00001 Hz). The startup check never froze a table, matching the real run.
- One-second plots and qualification interval endpoints are approximate to one
  second. Exact event sweeps establish that a short three-track reception event
  was not missed between plot ticks. Startup was also checked at every original
  calibration observation, matching production decision opportunities.

These findings do not prove there was no unidentified third signal in the raw IQ.
They establish that the recorded, identified evidence never supplied three
concurrent usable tracks. TLE visibility predicts geometric opportunities; it
does not establish reception, successful decoding, or calibration eligibility.

## Predicted three-satellite opportunities during the capture

The shaded windows come from the existing `tle11_26_26` visibility plan at the
declared known site, with a **10-degree elevation mask**. A row's satellite list
is the union over its window, not necessarily a fixed simultaneous set. These
are predicted windows, not observed three-satellite reception intervals.

| Predicted window | Satellites predicted during the window | What prevented startup |
|---|---|---|
| 10:22:30–10:25:18 | 41917, 43251, 43256, 43928 | 43256 and 41917 qualified together only until approximately 10:22:37, when 43256 exceeded the 30-second Channel 3 freshness limit. 43251 was not identity-confirmed until approximately 10:25:07, produced its first usable Channel 3 measurement at 10:25:18, and qualified only at 10:26:09. 43928 never acquired a confirmed received identity in these logs. |
| 10:28:38–10:32:35 | 43251, 43253, 43479, 43928 | 43251 lost qualification at approximately 10:30:57 after a Channel 3 gap exceeded 30 seconds. 43479 qualified at 10:31:20, approximately 23 seconds later. 43253 was identity-confirmed only at 10:33:43 and qualified at 10:34:26, after this predicted window. 43928 remained unconfirmed. |
| 10:40:35–10:41:30 | 43253, 43258, 43480 | 43253 had already exceeded the freshness limit at approximately 10:40:29. Its later sparse measurements did not rebuild a qualifying rolling window. 43480 had only 29 usable Channel 3 points in the entire capture, below the 30-point minimum. 43258 was identity-confirmed only at 10:42:56 and qualified at 10:43:36, after this window. |

Later, from approximately **10:47:09 to the end**, 43258 and 43481 had recent
identified reception together. That was still only two; 43481 collected just
23 usable Channel 3 observations and never qualified.

## Individual calibration availability

| NORAD | Total usable Channel 3 observations | Qualified intervals (one-second display resolution) |
|---|---:|---|
| 43256 | 129 | 10:19:36–10:22:37 |
| 41917 | 85 | 10:22:29–10:24:03; 10:24:29–10:25:29 |
| 43251 | 369 | 10:26:09–10:30:57 |
| 43479 | 61 | 10:31:20–10:33:10 |
| 43253 | 462 | 10:34:26–10:40:29 |
| 43480 | 29 | Never: insufficient points |
| 43258 | 401 | 10:43:36–10:48:46 |
| 43481 | 23 | Never: insufficient points |

The only two-qualified overlap was approximately **10:22:29–10:22:37**,
43256 plus 41917. Startup needed three.

An individual track's total points across the capture are not its current
calibration window. The bounded rolling window is 120 seconds, with at least
30 points over at least 30 seconds. The earlier 70% of elapsed time supplies
training, followed by independent later holdout with at least 10 points over
at least 5 seconds and a 10 ms/raw-sample separation guard. Its last usable
Channel 3 observation must also be no more than 30 seconds old.

Examples from `qualification_timeline.csv`:

- At approximately 10:30:57, 43251 had 126 stored window points (91 training,
  35 holdout) but its last Channel 3 measurement was 30.175 seconds old:
  `CALIBRATION_TRACK_NOT_RECENT`. A later isolated measurement left only one
  holdout point, so it did not requalify.
- At approximately 10:33:10, 43479 had 33 stored points but only three later
  holdout points: `WAITING_FOR_INDEPENDENT_LATER_HOLDOUT`. Its 61 total points
  across the capture did not fix that chronological split.
- At approximately 10:40:29, 43253 still had 84 stored points (66 training,
  18 holdout), but its last Channel 3 measurement was 30.315 seconds old.
  Later, at approximately 10:41:36, its current stored window had only 17 points.

The saved RMS limit was **10,000 Hz**. None of the 1,559 original decisions
were RMS-limit failures: 1,301 were individually qualified, 232 waited for
points/span, and 26 waited for independent later holdout. These are decisions
at successive observations, not numbers of distinct satellites. Increasing
the RMS limit would not change this run's startup result.

## Capture integrity and scope

The requested full 1,800 seconds were saved: 3,643,200,000 complex samples at
2,024,000 samples/s, with the raw CU8 file exactly 7,286,400,000 bytes. Original
capture logs report no interruption or asynchronous capture error. The monitor
does not establish calibrated absolute UTC or independently prove hardware
sample continuity; those limitations remain. Times here use the saved sample
UTC model, not an independently measured UTC reference.

Production code, active configurations, original data, and prior reports were
not edited. Only standalone analysis tools and new audit outputs were added.
All 37 shared DSP/orbit/EKF core hashes match the existing baseline, recorded
in `shared_math_integrity.csv`. No Windows/Linux/Pi production build was changed.

## Evidence and reproduction

- `validation.txt`: replay and overlap maximum checks.
- `reception_events.csv`: causal event availability, reception time, identity,
  and original sample spans.
- `exact_recent_reception_intervals.csv`: event-resolution intervals by source.
- `two_plus_recent_reception_intervals.csv`: observed recent-reception pairs.
- `three_plus_recent_reception_intervals.csv`: header only; no qualifying rows.
- `literal_IQ_interval_overlaps.csv`: literal logged three-identity overlaps;
  header only.
- `qualification_timeline.csv`, `qualified_intervals.csv`, `satellite_summary.csv`:
  per-track reasons, ages, counts, RMS, and eligibility.
- `original_calibration_status_counts.csv`: original per-observation outcomes.
- `input_and_tool_sha256.csv`: SHA256 of original sidecars, analysis tools,
  executable and previously generated visibility-window input. The 7.2864 GB
  IQ file was size-checked; it was not hashed or re-demodulated for this audit.

The new numerical tool is `windows_sdr/analysis_tools/audit_received_overlap.cpp`.
It calls the existing production C++ calibration class; Python only draws the
plot. To reproduce from the handoff root, select a **new output directory**:

```powershell
.\windows_sdr\rtlsdr\bin\audit_received_overlap.exe `
  .\iridium_pipeline\results\windows_live_20261126_101850_9d3c8f `
  .\iridium_pipeline\results\NEW_OVERLAP_REVIEW
& 'C:\Users\admiin\AppData\Local\Python\pythoncore-3.14-64\python.exe' -B `
  .\windows_sdr\analysis_tools\plot_received_overlap.py `
  .\iridium_pipeline\results\windows_live_20261126_101850_9d3c8f `
  .\iridium_pipeline\results\NEW_OVERLAP_REVIEW
```
