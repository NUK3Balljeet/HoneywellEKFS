# Stage 9.6 additional Iridium frequency recovery

**Later update:** full historical constellation matching now discriminates all
five requested IDs. The frequency counts below remain unchanged; their earlier
NORAD-unresolved status is superseded by
[the completed constellation/positioning pipeline](CONSTELLATION_MATCHING_AND_STATIC_POSITIONING.md).

**Real RF recovery succeeded; independently dated NORAD identification remains
unresolved.** The existing five-minute extraction is preserved. A full waveform
scan of the ten-minute file recovered **31** unique, crosschecked ring-alert
frequency observations with decoded protocol IDs **65, 72 and 99**. The undated
short recording independently recovered **12** for protocol ID **43**.

## Method

`tools/recover_additional_iridium.py` is a source-selection and provenance wrapper
around the **unchanged Stage 9.2 pipeline**. The detector settings and protocol
decoder are unchanged: spectral prefix detection, automatic coherent-prefix
selection, phase-slope frequency fitting, trimmed/ML/autocorrelation checks,
demodulation, and BCH/parity-supported packet identity. Toolkit commit remains
`7938ae032e2a4e0da554a611ebc7f12a23101e0f`.

The wrapper handles a local file or explicit ZIP member without copying IQ.
It scans the entire selected recording, not only archived log timestamps. Logs,
plots, known receiver coordinates and orbit predictions do not guide detection,
frequency estimation or identity decoding. A second bounded-memory pass reads
the detected burst windows. Source sample intervals, raw-window hashes and full
input hashes are saved. Source-specific observation IDs and common-clock groups
replace the original five-minute CLI's fixed source label; no observations are
misattributed to the five-minute hash.

The unsigned interleaved I+jQ, 2.4 MS/s and 1625.8 MHz tuning remain documented
interpretations. Successful decoding supports compatibility; it is not RF/sample
clock calibration. The short file uses the same explicitly declared hypothesis
without asserting a known acquisition date or configuration readback.

## Results

Strict rows require validated protocol identity, the original primary frequency
screen, autocorrelation agreement, a unique channel candidate and a unique
integration. Less-qualified candidates remain in the complete JSONL output.

| Session | Scanned complex samples | Prefix candidates | Primary-consistent frequency estimates | Unique validated protocol packets | Strict frequency + protocol packets |
|---|---:|---:|---:|---:|---:|
| Five minute, preserved Stage 9.2 | 720,000,000 | 1,269 | 394 | 41 | 37 |
| Ten minute, new full scan | 1,440,000,000 | 2,166 | 703 | 31 | 31 |
| Short, undated | 72,000,000 | 195 | 67 | 12 | 12 |

| Session | Protocol ID | Strict count | Relative-time span, seconds |
|---|---:|---:|---:|
| Five minute | 67 | 35 | 54.953507–297.860637 |
| Five minute | 71 | 2 | 15.894683–20.214683 |
| Ten minute | 65 | 15 | 486.375497–552.794723 |
| Ten minute | 72 | 9 | 4.154197–199.365817 |
| Ten minute | 99 | 7 | 132.045270–262.633883 |
| Short, undated | 43 | 12 | 0.138963–29.839430 |

There are **80** strict observations across three separate source clocks.
The counts support multiple distinct **transmitted protocol identities**.
Different validated identity fields are strong evidence for multiple emitters
under the protocol's allocation semantics, but do not supply independently
verified catalog numbers or a dated one-to-one physical-spacecraft mapping.
The results do not establish simultaneous useful geometry: ID 65 is observed
late in the ten-minute recording, while 72/99 occur earlier.

The nominal ring-alert carrier is 1,626,270,833.3333333 Hz, preserving Stage 9.2
channel-7 interpretation and received-minus-nominal sign. Exported offsets still
contain receiver/transmitter frequency error and sample-clock effects. They are
**frequency observations**, not independently calibrated absolute Doppler.
Total physical covariance, absolute UTC and NORAD are deliberately null.

## Comparison against archived decoder output

The existing lossless log parser retained all 28 five-minute IRA lines and all
16 ten-minute IRA lines, including invalid ID-0/geometry/truncation cases.
After independent extraction, rows were compared only when session and protocol
ID agreed and the relative event times differed by less than 20 ms. Frequency
agreement was not a match-selection criterion.

- Five minute: 23 matches; waveform-minus-log frequency RMS **109.80 Hz**;
  median prefix-integration-minus-log-event difference **-1.438 ms**.
- Ten minute: 14 matches; frequency RMS **132.05 Hz**; median time difference
  **-1.420 ms**.

The legacy received-frequency fields lie on a 128 Hz lattice and use a different
event timestamp definition. These comparisons corroborate source correspondence;
their RMS is neither measurement uncertainty nor positioning accuracy. The
millisecond differences do not align either file to UTC. Unmatched old lines are
retained and are not silently promoted to validated waveform observations.

## Identification investigation

The archive's protocol IDs are not spacecraft names or NORAD numbers. The
[upstream format documentation](https://github.com/muccc/iridium-toolkit/blob/master/FORMAT.md)
distinguishes the seven-bit ID from the object name. The supplied previous-team
`SatIDmap.py` maps names such as IRIDIUM 167 to catalog IDs; it does not map
received ID 67 to that name. **No ID+100 conversion is used.**

The upstream
[satmap implementation](https://github.com/muccc/iridium-toolkit/blob/master/iridiumtk/reassembler/id_sat_map.py)
finds the closest propagated satellite to decoded high-altitude coordinates.
That procedure alone would be trajectory proximity, which this task explicitly
does not accept as independent catalog identification. It was inspected, not
used to certify identities. Beam ground positions are not spacecraft ephemerides.
The public-source review did not produce a dated October 30 mapping for these
captures; that is a result of this search, not a claim that no such source exists.

| Protocol ID | Archived/catalog claim | Current decision |
|---|---|---|
| 67 | Analyst association with IRIDIUM 167 / 43931; Stage 9.3 conditional fit | Conditional candidate, not dated independent mapping |
| 71 | No supported mapping recovered | NORAD unknown |
| 65, 72, 99 | Independently redecoded from ten-minute IQ | NORAD unknown |
| 43 | Short-file PDF says IRIDIUM 140 / 43252 using a 2020 map | Undated/stale-source claim; not October 30 identification |

## Reproduce and artifacts

```powershell
python -B tools/recover_additional_iridium.py --input capture_ira_10min-002.iq --output docs/stage96_repeat_ten
python -B tools/recover_additional_iridium.py --input SattliteRAWDATA/SATDATA/Data/capture_ira.iq --output docs/stage96_repeat_short
python -B tools/assess_multisatellite_recovery.py --output docs/stage96_repeat_assessment
```

The assessment command reads the canonical recovery directories from `SESSIONS`
in its source. Repeated recovery directories can be compared by hash; they do
not automatically replace the canonical inputs.

Authoritative outputs are `docs/stage96/ten_minute_recovery/`,
`unknown_short_recovery/` and `assessment/`. They contain full detection and
observation records, compact frequency JSONL, source/window hashes, comparison
CSVs, an 80-row `satellite_observations.csv`, grouped summaries,
`recovered_frequency_tracks.png` and `legacy_comparison.png`. The waveform tracks
are plotted separately for each capture, with unknown UTC/NORAD labels.
No synthetic values or guessed satellite orbits were substituted.
