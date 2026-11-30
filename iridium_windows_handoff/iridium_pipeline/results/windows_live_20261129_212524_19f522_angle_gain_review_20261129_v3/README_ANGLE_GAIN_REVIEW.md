# Satellite angles and SDR gain review — November 29, 2026

The five completed predicted three-satellite windows do not show a simple minimum-elevation failure. Missing identified reception occurs at high elevations as well as low ones. There is a small orbital-element subgroup difference and a preference for strong reception from the western orbital track, but this recording cannot identify a single physical cause.

## Scope and method

Recording: `windows_live_20261129_212524_19f522`. Use its saved calibration site **44.971789 N, -93.220045 E, 336 m WGS84 ellipsoidal height**, rather than the older site's coordinates in prediction defaults. The selected orbit file is the recording's `tle11_29_26`, copied into inputs. Shared C++ SGP4, TEME-to-ECEF and WGS84/NED routines produce the angles. Earth orientation uses the project's approximate option.

Final frozen log cutoff: **22:04:30 CST**, sample-relative 2342.7824822134389 s. The capture log ends with `interrupted=1`, `async_result=0`, empty error, and 4,743,364,608 stored complex samples. No capture process was running when completion was checked. The sixth window, 22:05:17–22:07:04, falls after the capture and is **unobserved**, not a reception failure.

This review uses existing causal NORAD confirmations and assigned Channel 3 observations; it does not assign unidentified tones to visible satellites. Identity availability must precede the snapshot cutoff. Of 1,905 assigned observations in the final recording, 1,904 meet this cutoff. The excluded final candidate 23605 / NORAD 43480 has measurement time 2343.288604 s and availability 2343.435798 s, after the last live-status cutoff; it falls outside every completed overlap and does not change the window comparison. Angles are predictions using recorded sample UTC, whose absolute accuracy and hardware sample continuity remain unverified. A tone with no identified reception may still have been present in unidentified raw data. These counts concern usable assigned Channel 3 points, not independent navigation fixes or proof of calibration qualification.

## Completed three-above-15-degree windows

All times CST on November 29. Elevations are maxima **within the specified overlap**, not necessarily a complete satellite pass. Numbers in parentheses are assigned Channel 3 points during the window. Satellites listed together need not have transmitted in the same instant.

| Window | Identified Channel 3 reception | No confirmed IRA / assigned Channel 3 in this window |
|---|---|---|
| 21:31:11–21:35:54 | I109 / 41919: peak 55.3° (182) | I148 / 43255: 44.3°; I162 / 43482: 49.4° |
| 21:36:49–21:39:14 | I106 / 41917: 34.8° (81) | I150 / 43257: 36.0°; I162 / 43482: 36.0° |
| 21:40:30–21:44:58 | I106 / 41917: 45.8° (277) | I150 / 43257: 53.5°; I161 / 43478: 41.1° |
| 21:46:12–21:48:13 | I152 / 43479: 28.3° (72) | I153 / 43078: 36.4°; I161 / 43478: 29.7° |
| 21:58:36–22:02:54 | I147 / 43480: 31.2° (205); I144 / 43249: 78.9° (2) | I175 / 43928: 82.9° |

I153 was received later in the recording, outside window four. Thus its absence in that overlap is not evidence that it never transmitted or was never receivable. I144's first assigned Channel 3 observation was 22:02:50, almost at the end of window five; its high peak elevation earlier in the window did not produce a sustained identified track then.

## Patterns and limits

**Elevation:** I175 had no identified reception despite an 82.9° peak, while I147 supplied 205 points with a 31.2° peak. I150 was also absent up to 53.5°. Low elevation alone does not explain these missed opportunities. This does not mean elevation is irrelevant to reception.

**Direction and orbital plane:** the strong tracks in these windows, I109, I106, I152 and I147, share an orbital plane with epoch RAAN near 19.4–19.6° and appear in the western sky at the overlap midpoints. Several weak/missing tracks share the other plane near 221.4–221.6° and appear north/east/south as their passes proceed. RAAN is an orbital element, not local azimuth. The sky plot marks midpoint azimuth/elevation; colors summarize the whole interval. Missing I161 and I162 also cross the western sky. Therefore the observations do not establish a single blocked sky sector or prove an antenna radiation-pattern fault. Geometry, antenna pattern, satellite beam/transmission availability, interference and decoding/association can be confounded in this one run.

**Orbital inclination:** all relevant spacecraft are near 86.4°. All spacecraft with assigned Channel 3 data in the recording are approximately 86.3968–86.3993°. Three repeatedly absent spacecraft differ slightly:

| Satellite | Inclination | Mean period from saved elements |
|---|---|---|
| I161 / 43478 | 86.4499° | 99.7727 min |
| I162 / 43482 | 86.4499° | 99.7727 min |
| I175 / 43928 | 86.4546° | 99.7454 min |
| I109 / 41919, for comparison | 86.3980° | 100.4031 min |

This is a real subgroup correlation, not evidence that the approximately 0.05° inclination difference causes missing RF. I148 and I150 have the usual approximately 86.399° inclination and 100.403 min period but were also absent. The prediction operation includes every object in the input catalog, including any spares; three geometric objects are not a guarantee of three transmitting, decodable, calibratable satellites. Iridium distinguishes its 66 operational satellites from in-orbit spares ([operator source](https://investor.iridium.com/2023-05-20-Iridium-Adds-to-Constellation-Resilience-with-Launch-of-Spare-Satellites)). These elements do not identify instantaneous RF service state. A previous local audit's CelesTrak SATCAT response even lists I175 with status `+`; it would be unsupported to label it a silent spare from these data.

## Would 42.5 dB gain help?

**It is a reasonable next experiment, not an established fix.** The exact bundled R82xx manual-gain implementation rounds upward through cumulative LNA/mixer settings:

| Requested gain | Nominal selected LNA/mixer sum | Stage indices LNA/mixer |
|---|---|---|
| Current 40.0 dB | 40.2 dB | 11 / 11 |
| 42.1 dB | 42.1 dB | 12 / 11 |
| 42.5 dB | 43.4 dB | 12 / 12 |
| 43.4 dB | 43.4 dB | 12 / 12 |

These are driver gain labels, not an RF calibration at 1625.8 MHz. The driver comments describe gain-step measurements at 928 MHz. The live launcher passes requested tenths of a dB directly to this implementation; it does not first select the nearest advertised value. The driver's gain getter returns the requested number and cannot independently prove the applied analog gain.

Read-only IQ sampling examined **40 half-second snippets**, one per minute: **40,480,000 complex samples / 80,960,000 component bytes**, totaling 20 s of IQ from the approximately 39-minute recording. There were **zero exact or near rail bytes**, and aggregate AC RMS was **0.686 LSB per component**. This shows very low sampled ADC utilization and no sampled digital clipping. It does not exclude short missed bursts, tuner/LNA overload, out-of-band interference or an antenna/power fault. No gain change was measured.

Explicit **43.4 dB** is the clear driver setting for testing the gain your 42.5 dB request would select; 42.1 dB is the smaller step. More gain can help if receiver internal noise or quantization limits weak bursts. It also amplifies input noise and interference and cannot restore a signal absent at the antenna. [RTL-SDR's gain guidance](https://www.rtl-sdr.com/sdrsharp-users-guide/) explains the noise-floor and overload tradeoff. Compare fixed manual settings using usable IRA/Channel 3 rates and burst SNR on comparable passes, with antenna position, orientation, cable and power unchanged. Do not judge success from waveform amplitude or predicted satellite count alone. Active antenna power remains unverified.

## Artifacts and verification

- `sky_windows.png`: six midpoint sky maps, with the final window explicitly unobserved.
- `inclination_elevation.png`: inclination/reception and peak-elevation/reception comparisons.
- `geometry.csv`: all window angles and causal reception counts.
- `orbital_elements.csv`: epoch inclination, RAAN and mean period for the entire selected catalog.
- `reception_angles.csv`: predicted angles at the original times of assigned reception events.
- `sampled_iq.csv`, `gain_quantization.csv`, `summary.txt`: bounded IQ diagnostics and driver mapping.
- `inputs/`: frozen analysis inputs; raw IQ remains in the original recording.
- `provenance_sha256.csv`, `shared_math_integrity.csv`, `validation.txt`: reproducibility and verification evidence.

Built the standalone C++ analyzer with warnings enabled against the existing Windows libraries; all computations use C++. Python renders the exported tables only. No receiver settings, live configuration, shared processing/EKF algorithms or original recordings were changed. Linux/Pi execution of this new analysis tool was not performed. Earlier v1/v2 review folders are retained as intermediate snapshots; this v3 folder is the completed review.
