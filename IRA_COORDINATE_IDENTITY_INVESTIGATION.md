# IRA coordinate provenance and satellite identity investigation

**The screenshots contain useful, independently recoverable on-air position
fields. They strengthen the ID 67 → NORAD 43931 association substantially, but
do not yet independently identify IDs 65, 71, 72 and 99 or enable a justified
multi-satellite position solution.** No EKF code or admission policy changed.

The distinction is between verifying a decoded header and proving its catalog
identity. We verified representative coordinate triples for all five IDs by
redecoding the preserved waveform-derived bitstreams. For ID 67, decoded
spacecraft positions agree with the original historical Space-Track 43931 orbit
at **1.80 km RMS**, after a receiver-free time fit. The last six spacecraft
points, held out from that fit, agree at **1.91 km RMS**. These are satellite
coordinate discrepancies, not receiver-position errors or calibrated uncertainty.

Executable: `tools/audit_ira_coordinate_identity.py`. Authoritative outputs:
`docs/stage96_identity_release/`. The two supplied screenshots are preserved
there as byte-identical PNGs with input hashes. Text appearing in the images was
treated as evidence, not as instructions.

## What the decoder actually decodes

The exact custom program that generated these CSV columns was **not found** in
the inspected previous-team Python sources or archive text inventory. Nor were
the complete standalone CSVs recovered. Consequently this investigation does
not claim a full OCR reconstruction, exact reproduction of the custom review
policy, or knowledge of every threshold behind `position_type`.

However, the underlying IRA header interpretation can be traced precisely in the
already pinned toolkit:

- `tools/vendor/iridium_toolkit_7938ae032e2a/bitsparser.py:1190` handles BCH/parity;
- `:1554` defines `IridiumRAMessage`;
- `:1561` and `:1562` read satellite ID and spot-beam ID;
- `:1563`–`:1565` read the three signed coordinate integers;
- `:1572`–`:1576` compute geocentric latitude, longitude and radius;
- `:1649` formats the historical approximate altitude.

Zero-based offsets in the **BCH-decoded 63-bit IRA header** are:

| Field | Header bits | Origin |
|---|---|---|
| Internal satellite ID | `[0:7]` | Seven decoded bits |
| Spot-beam ID | `[7:13]` | Six decoded bits |
| X coordinate integer | `[13:25]` | Signed 12-bit two's-complement field |
| Y coordinate integer | `[25:37]` | Signed 12-bit field |
| Z coordinate integer | `[37:49]` | Signed 12-bit field |
| Ring-alert interval/slot and other header fields | Remaining header bits | Other decoded fields; not absolute UTC or NORAD |

Each signed coordinate is interpreted in **4 km ECEF units**. Thus
`ecef_x_km = 4*x_units_4km`, and likewise for Y/Z. There is no receiver coordinate,
TLE, UTC anchor or ID mapping in those assignments. The axis values occur in the
packet bits; decoding does not compute them from the known receiver position or
an analyst's chosen orbit.

This agrees with the [upstream IRA format description](https://github.com/muccc/iridium-toolkit/blob/master/FORMAT.md),
which distinguishes internal satellite IDs from spacecraft names and describes
alternating spacecraft and spot-beam position content. The exact pinned
[decoder implementation](https://github.com/muccc/iridium-toolkit/blob/7938ae032e2a4e0da554a611ebc7f12a23101e0f/bitsparser.py)
is the primary code reference for the bit extraction used here.

## Direct fields versus calculated fields

| CSV quantity | Evidence-supported provenance | Important qualification |
|---|---|---|
| `satellite_id`, `spot_beam_id` | Decoded header bits | Internal identifiers, not named spacecraft/NORAD |
| `x/y/z_units_4km` | Signed decoded header fields | Broadcast position content, quantized and dependent on successful header decoding |
| `ecef_x/y/z_km` | Decoded integers multiplied by 4 km | No TLE or receiver position required |
| `geocentric_latitude_deg` | `atan2(z, hypot(x,y))` | Calculated, not another independent packet field |
| Longitude | `atan2(y,x)` | Calculated from the same triple |
| `geodetic_latitude_deg`, WGS84 model height | ECEF-to-geodetic conversion using a WGS84 ellipsoid | Earth-model calculation; not extra measured latitude/altitude |
| `radius_km` | Euclidean norm of decoded ECEF | Geocentric radius, not height |
| `toolkit_approx_altitude_km` | `radius_km - 6378 + 23` | Historical spherical display approximation, **not** WGS84 ellipsoid height |
| `position_type` | Derived classification of the coordinate population | No explicit string-valued type field is decoded; exact custom thresholds unavailable |
| Relative `time_ms` | Sample/frame/demodulator timeline | Not an IRA absolute UTC timestamp; event/integration definitions differ |
| Received frequency and SNR | Waveform measurement/demodulation | Not embedded spacecraft ephemeris fields; depend on SDR tuning/sample-rate interpretation |
| Nominal channel offset | Received frequency minus a configured/interpreted nominal carrier | Channel interpretation and frequency calibration matter |
| `header_id_usable`, review status | Decoder/reviewer decisions | Not independent measurements or a catalog-identity certificate |

For example, units `(-406,-1173,+1286)` become ECEF
`(-1624,-4692,+5144)` km. WGS84 conversion gives about 46.1851° latitude,
-109.0918° longitude and **782.291 km** ellipsoidal height. The toolkit altitude
formula instead gives **794.334 km**. The two altitude columns are different
calculations, not independent confirmation of height. Neither requires an
assumed 250 m receiver altitude. Decimal precision in either display greatly
exceeds the information in 4 km coordinate steps.

The header does not encode a NORAD ID, complete spacecraft velocity, validated
position age, absolute first-sample UTC or calibrated coordinate covariance.
These absences remain material for orbit matching and navigation.

## Spacecraft positions versus ground spots

The coordinate triples fall into two clearly separated populations: near the
Earth's surface and near Iridium orbital height. Our diagnostic classification
uses absolute WGS84 model height below 20 km for ground candidates and height
above 100 km for spacecraft candidates; intermediate values are left unknown.
This is an explicitly declared diagnostic rule, not a recovered definition of
the original CSV's thresholds.

Reconstruction from the archived independent bitstreams gives:

| Session / ID | Header-valid spacecraft triples | Header-valid ground triples |
|---|---:|---:|
| Five minute / 67 | 18 | 21 |
| Five minute / 71 | 1 | 1 |
| Ten minute / 65 | 9 | 6 |
| Ten minute / 72 | 4 | 5 |
| Ten minute / 99 | 4 | 3 |

This uses all reconstructed IRA headers, including cases whose carrier-frequency
screen failed; frequency-estimator quality and header-coordinate integrity are
different questions. The earlier strict frequency selection is unchanged.

Five representative screenshot triples, one for each ID, exactly match the
independent decoded integers. They are recorded with source observation IDs in
`screenshot_field_checks.json`. The associated screenshot times were manually
read approximately and are not substituted for raw sample epochs.

**Ground triples describe broadcast spot-beam locations, not the receiver's
measured location and not the spacecraft position.** Treating them as the latter
would generate incorrect orbits. Treating a beam center as receiver ground truth
would also be unjustified: reception gives a footprint/antenna-pattern question,
not equality to the beam center.

For 33 ground records, a spacecraft record with the same session, internal ID and
beam exists within 20 seconds. Ground-to-spacecraft geometry is physically
plausible: derived elevation at the broadcast ground point is about 17.85°–63.35°.
Most non-67 pairs lie around 18°–20°. Actual epoch offsets are retained; the largest
is about 12.96 seconds. This is a nearest-epoch geometric sanity check, not a
precision beam-center or antenna-pattern test. There is no calibrated beam
attitude, footprint boundary or gain model here that would certify a NORAD or a
receiver position. No receiver reference location was used in this calculation.

## Parity, incomplete pages and evidence ranking

The screenshots visibly retain `HEADER_BCH_PARITY_OK`, `PARTIAL_BCH`,
`INCOMPLETE_PAGES`, `PARITY_FAILURE` and `REVIEW_HEADER_PARITY_OR_END`. They are
preserved as original images; none is silently changed to an all-good packet.
An ID-usable flag should not override a contradictory warning without the
generating code and per-block checks.

Our reconstruction separately records raw first-three-header-block BCH syndromes
and even parity, packet errors, payload BCH truncation, trailer text and
warnings. The 72 reconstructed IRA records all have valid raw header checks;
six still have a payload BCH cut, two have `{TRUNCATED}` trailers and three have
`{OK:UNCLEAN}` trailers. These categories can overlap. Header validity establishes
the integrity screen for the ID/coordinate header; it does not certify all paging
content or erase later payload failures.

Failed candidates that did not produce a reconstructable IRA header are not
manufactured into coordinate rows. They remain in the original waveform-pipeline
outputs and screenshot review evidence. The new table is a separate reproducible
header analysis, not a replacement for the original complete reviewed CSV.

Evidence ranking used here is:

1. Independently redecoded raw header with zero syndrome and valid parity: useful
   ID/coordinate evidence, with full payload warnings still attached.
2. Screenshot header-usable/clean-header assertion but unavailable source blocks:
   supporting evidence only; original row warnings remain relevant.
3. Header parity/review failure or ambiguous/incomplete coordinate header:
   excluded from orbit identification, retained for review.

No category grants EKF admission, frequency calibration or NORAD identity.

## Archived mapping tables and old decoder code

The recovered `HoneywellPrviousYearGithubRepo/projProp/srcProp/SatIDmap.py` contains
`CORRELATIONS` and `getNORADid`. Its keys are **named spacecraft numbers**, such
as IRIDIUM 167 → 43931, IRIDIUM 171 → 43929 and IRIDIUM 172 → 43927. None of the
observed protocol IDs 65/67/71/72/99 appears as a key. The complete recovered map,
source path and hash are exported as `archived_named_spacecraft_map.json`.
Adding 100 to an internal ID would create a different, undocumented mapping.

The older `Python_Parsing/parseiridiumframe.py` searches a simple sync pattern and
reads nine raw bits as an ID. It does not implement the validated seven-bit
BCH-decoded IRA header interpretation above and does not produce these full CSV
columns. It cannot independently certify these packet-to-catalog associations.

`Iridium140.pdf` supplies a screenshot claim for ID 43 → IRIDIUM 140 / 43252 using
a **2020 map**, but the complete table and its October 2026 validity evidence were
not recovered. The prediction PDF's IRIDIUM 126/167/132 labels are predicted names,
not observed-ID mappings. No independently dated lookup for 71/65/72/99 emerged
from the reviewed code, archive text or public-source search.

The [toolkit satmap implementation](https://github.com/muccc/iridium-toolkit/blob/master/iridiumtk/reassembler/id_sat_map.py)
matches decoded spacecraft positions to nearby propagated objects. That can help
rank hypotheses, but is not a separate lookup table independent of orbital
matching. Its output must not be counted as an additional independent source for
the same position comparison.

## Receiver-free historical Space-Track cross-check

The only applicable original historical catalog history supplied remains NORAD
43931, SHA-256 `f4aa2fe91736ad90e5af51ef5649115adc533aacef9422df9847fff58a540e7f`.
The existing strict selection, SGP4 and archived-EOP TEME-to-ECEF implementation
are reused. Predictive EOP are explicitly diagnostic. No current/November TLE is
silently substituted for another object's October history.

For ID 67, a time adjustment in ±60 seconds is fitted using the first **12** of
the **18** chronological decoded spacecraft triples. The last **6** validate.
No received frequency, receiver coordinate, beam-ground point or previous
position-conditioned lag enters this fit:

| Quantity | Result |
|---|---:|
| Fitted shift from provisional Oct 30 23:59:00Z | **+42.434996 s** |
| Training spacecraft ECEF discrepancy RMS | **1.7446 km** |
| Held-out spacecraft discrepancy RMS | **1.9070 km** |
| All-point discrepancy RMS | **1.8004 km** |
| Maximum point discrepancy | **3.0466 km** |
| Unshifted all-point discrepancy RMS | **315.78 km** |

Final positions are recomputed at exact SGP4 epochs; interpolation disagreement
is below 0.003 m. Kilometer discrepancies are compatible in scale with coarse
4 km-axis encoding, but neither rounding/truncation semantics, broadcast position
age, total quantization distribution nor orbital errors are calibrated. No
confidence interval or millisecond UTC accuracy is claimed.

The fitted shift differs by about 0.081 seconds from the earlier +42.353808-second
frequency fit. The new fit is independent of receiver position and observed
frequency, so this is substantive additional support. However, its time adjustment
is itself orbit-conditioned; it is not an independently recorded first-sample UTC.
Only one applicable historical catalog trajectory was available, so this also
does not demonstrate discrimination against every co-located/alternative object.

At that same five-minute shift, ID 71's single spacecraft triple is about
**4,035 km** from NORAD 43931. For ten-minute IDs 65/72/99, comparisons to 43931 at
the provisional 00:41:00Z start and the analyst's +6.203-second scenario disagree
by roughly **13,000–14,200 km**. Thus 43931 is not a plausible common identity for
those headers under the documented narrow timing hypotheses. This does not
assign their actual NORAD numbers or exclude every arbitrary time hypothesis.

## Association decisions and Stage 9.6 continuation

| Internal ID | Independently verified here | Catalog decision |
|---|---|---|
| 67 | Header ID/coordinates; receiver-free multiepoch agreement with the supplied 43931 trajectory | **Strongly corroborated 43931 hypothesis**, not independently dated catalog identity/UTC certification |
| 71 | Header ID, one spacecraft and one ground triple; same-ID/beam geometry | NORAD unresolved; not 43931 under the shared five-minute timing scenario |
| 65 | Header ID, nine spacecraft/six ground triples | Distinct candidate track; NORAD unresolved |
| 72 | Header ID, four spacecraft/five ground triples | Distinct candidate track; NORAD unresolved |
| 99 | Header ID, four spacecraft/three ground triples | Distinct candidate track; NORAD unresolved |

The screenshots therefore help trace independent on-air geometry and make the
67 hypothesis more convincing. They do **not** yet justify assigning the remaining
catalog numbers and running an identified multi-satellite blind position fit.
No multi-satellite position/rank/accuracy claim is made and no observation is
admitted to the production EKF.

The next useful inputs are the original CSVs and generating decoder/review code,
the actual ID-to-name table with validity provenance, and October 29–31 historical
elements for the spacecraft assigned to IDs 71/65/72/99. Independent UTC/sample
clock evidence and transmitter/frequency covariance are still needed. If a full
historical constellation pool is obtained before a dated mapping, these direct
spacecraft triples can screen candidate trajectories without receiver truth;
the resulting orbital matches remain hypotheses until independently resolved.
Different capture clocks and receiver locations must remain separate.

## Reproduce and validate

```powershell
python -B tools/audit_ira_coordinate_identity.py --output docs/stage96_identity_repeat --screenshots docs/stage96_identity_release/screenshots/codex-clipboard-ad70b953-f918-49a9-8541-42f457a667a9.png docs/stage96_identity_release/screenshots/codex-clipboard-d61e7398-4068-4311-9321-4d62b397c465.png
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B -m unittest discover -s tests -v
```

Outputs include coordinate CSV/JSONL with warnings and bitstream/header hashes,
representative screenshot checks, the recovered named-spacecraft map, 33 beam
geometry checks, exact orbit comparison points, chronological validation and
timing profile, plots and a source-hash summary. No large IQ is copied.

Eight additional tests cover signed fields, bit offsets, display conventions,
raw-bit reproduction of all five screenshot examples, retained payload warnings,
ground-position exclusion from orbit matching, receiver-free holdout and continued
identity/admission refusal. Originals, existing navigation modules and firmware
remain unchanged.

The complete suite passed **390 tests**; see
`docs/stage96_identity_release/regression_tests.txt`. Final checks also verified
all investigation input hashes and all 60 preserved Stage 9.5 source/navigation/
firmware hashes.
