# Stage 9.6 satellite archive audit

**Later input:** the separate full Space-Track constellation history has now been
parsed and used for orbit-derived matching and blind positioning. See
[the completed pipeline](CONSTELLATION_MATCHING_AND_STATIC_POSITIONING.md).
The four-file added-folder inventory and duplicate relationships below are
unchanged; the newly supplied constellation file is outside that folder.

**The added folder contains no new independently dated NORAD mapping or original
October orbital elements.** It contains four files: two PDFs, one DOCX and one
30-second IQ recording under the declared byte-format/sample-rate interpretation.
Three are byte-identical to earlier archive members; the DOCX has identical
extracted requirements text despite different container bytes.

The actual spelling is **`SattliteRAWDATA/SATDATA/`**, not `SattilteRAWDATA`.
Both subfolders were recursively inspected, including hidden-file enumeration.
No file was moved, renamed or overwritten. Large IQ sources were streamed in
place; no raw recording was copied or extracted from ZIP to disk.

## Actual contents

Paths below are relative to `SattliteRAWDATA/SATDATA/`.

| Path | Bytes | SHA-256 |
|---|---:|---|
| `10_30_2026_NewCapture/predicted_SAT_overhead_10-30-2026.pdf` | 534,531 | `6e4f06a5b4f777e89c4f2a8dd456fff7986ef3174e9281083c80aefc1bf3e796` |
| `Data/capture_ira.iq` | 144,000,000 | `a6bd57e580e1e873231b6ad522197c21dfa7972609681f816f7e667eae4ea4a3` |
| `Iridium140.pdf` | 262,106 | `103990798f648077a9b83b804132f0e10d219f097e9b5492bb54dc9185a2567e` |
| `URS-FRS-DDS.docx` | 140,059 | `a89c93799ebcc89b089c5a094f18cf149cfe445501c02976ed60988897fbddba` |

The IQ and PDF hashes exactly match corresponding `Tyson/` members in the
existing `Honeywell 2026 Fall -20261115T004107Z-1-001.zip` and `-003.zip` exports.
The requirements DOCX text hash is
`1002954d758f815cc3bdc5a445075ab09ea6fac9f44e3c503bf620fd6e13d4a7`
in both versions. It describes GNSS-denied positioning requirements, not signal
measurements, clock calibration or satellite identity.

`Data/` has no decoded packets, measurement tables, scripts, sidecars or orbital
elements. `10_30_2026_NewCapture/` has only its four-page prediction PDF. Neither
folder contains the five- or ten-minute IQ recordings.

## Related sources elsewhere in the project

| Dataset | Actual source | Bytes | Relationship/session |
|---|---|---:|---|
| Five-minute raw IQ | `Honeywell 2026 Fall -20261115T004107Z-1-003.zip!Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq` | 1,440,000,000 | Existing Stage 9.2 source; hash `d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1` |
| Ten-minute raw IQ | Root `capture_ira_10min-002.iq` | 2,880,000,000 | Fully scanned in place in this stage; hash `48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae` |
| Short raw IQ | Actual `SATDATA/Data/capture_ira.iq` | 144,000,000 | Duplicate older short recording; date/UTC not established |
| Five-minute decoded log | `-001.zip!Honeywell 2026 Fall /gr_iridium/5min.parsed` | 169,616 | Losslessly parsed existing log; 28 IRA lines including invalid ID 0 |
| Ten-minute decoded log | `-003.zip!Honeywell 2026 Fall /gr_iridium/10min.parsed` | 266,637 | 16 IRA lines including invalid ID 0 |
| Acquisition notes | `-001.zip!Honeywell 2026 Fall /Tyson/Data/5 and 10 minute recording info.docx` | 7,295 | Minute-level starts, sample rate, tuning, gain, two coordinate sets and analyst timing/height choices |
| Previously extracted frequencies | `docs/independent_iridium/assessment_v3/frequency_observations.jsonl` | See inventory/manifest | Existing immutable five-minute independent frequencies |
| Previous Doppler/orbit comparisons | `docs/real_iridium_orbit_comparison/run_v2/` and `docs/stage95_release/` | Multiple small files | Derived conditional fits, not original UTC/identity calibration |

The full ten-minute file is outside the added folder. Its nominal 600-second
duration, matching protocol IDs and post-extraction matches to 14 archived IRA
lines support recording correspondence. They do not independently timestamp the
first IQ sample. It is not another copy of the five-minute file or short file.

The existing archive inventory also retains numerical/vector Doppler products,
decoder comparison PDFs and plots. Their roles and original shortcomings remain
as documented in `OCTOBER_RF_PROVENANCE.md`. Prediction screenshots and historical
fit curves are processed analyses, not independently received frequencies.

The new folders contain **no MATLAB/Python scripts**. Existing code candidates
include `HoneywellPrviousYearGithubRepo/Python_Parsing/` and
`projProp/srcProp/SatIDmap.py`; the latter maps spacecraft **names** to catalog
numbers, not received seven-bit protocol IDs. Older orbital CSV/JSON/MAT exports
in the previous-team tree have March/April epochs; November fixtures in
`tests/data/orbits/` remain unsuitable replacements for October elements.
The valid original Space-Track 43931 history remains at
`C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt`.

## Document and timing findings

PDF text, embedded images and rendered pages were inspected. `Iridium140.pdf`
page 1 says the acquisition date/time is unknown and uses an arbitrary October
evening prediction. Its screenshot selects October 15, 2026; that scenario is
not the acquisition date. Page 2 labels a buggy decoder result using a **2020
map**, asserting protocol ID 43 → IRIDIUM 140 → NORAD 43252. This is a useful
historical claim to investigate, not a dated October 30 identity source.

The overhead PDF predicts named IRIDIUM 126/167 at 18:59:30 local and 126/167/132
at 19:00:25. Displayed UTC is consistent with an America/Chicago interpretation.
It does not say that decoded IDs 71/67 correspond to those names, and does not
contain the source TLE lines. Visibility predictions cannot certify received
identity. The underlying `iridium_predict.m` is referenced but not supplied in
this added folder.

The original notes give:

| Session | Written local start | Provisional UTC if America/Chicago | Configuration |
|---|---|---|---|
| Five minute | Oct 30, 2026, about 18:59 | Oct 30, 23:59:00Z | 2.4 MS/s, 1625.8 MHz center, 40 dB gain |
| Ten minute | Oct 30, 2026, about 19:41 | Oct 31, 00:41:00Z | Same documented settings |

The note explicitly says the analyst **used** `2026-10-31T00:41:06.203` to obtain
results after a DST concern. It supplies no hardware clock, sample-start event,
latency or uncertainty provenance. It is an **analyst-selected timestamp**;
the digits do not establish millisecond acquisition timing. The same note's
250 m height is an assumed analyst value, not a surveyed ellipsoidal datum.

The notes give different receiver coordinates for the two recordings. No common
stationary receiver pose or clock continuity is established. All three captures
remain separate sessions; no ZIP modification, document creation or filesystem
timestamp is interpreted as an IQ acquisition epoch.

## Reproducibility and preservation

```powershell
python -B tools/audit_multisatellite_archive.py --output docs/stage96_repeat_audit
```

`docs/stage96/archive_audit/` contains a full file inventory with streaming hashes,
relevant ZIP-member hashes, complete archive-member metadata/CRC/sizes, archive
container hashes, text extractions with source labels, duplicate relationships,
legacy IRA tables and a navigation/firmware preservation reference. ZIP member
timestamps are explicitly classified as non-acquisition metadata. Irrelevant
archive members have metadata entries; only relevant members receive streamed
content hashes in this new audit. No large IQ is duplicated.

The related source and navigation/firmware hashes are rechecked by
`tools/assess_multisatellite_recovery.py`. The original Stage 9.2 extraction file
still has SHA-256 `e9a06ab4996a53d2fa6298a77d680050a265ba4d56dd4eea74cc67e769959084`.
