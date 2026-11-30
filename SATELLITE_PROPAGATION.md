# Stage 6 — Satellite propagation and historical Iridium validation

Completed software assessment and validation: 2026-11-14, America/Chicago. **The offline orbital implementation is functional and all 151 tests pass. Historical October 30 reproduction remains blocked by unavailable contemporaneous original elements and unresolved acquisition timing/identity.** No October satellite trajectory was fabricated, November elements were not substituted, and no recorded RF observation was fed to the EKF.

## 1. Existing implementation assessment

The prior Stage 6 code already implemented the principal orbit and frame calculations. It was reused, not replaced.

| Component | Existing functionality | Assessment/completion |
|---|---|---|
| `orbits/tle.py` | Loss-preserving 2LE/3LE loading, names, NORAD/Alpha-5 IDs, fixed columns/checksums, strict sgp4 parsing, epoch, source and element hash; latest-prior element selection | Functional. Added explicit Boolean/type validation and rejection of conflicting element sets at the same catalog ID/epoch when combining archives. Identical copies remain usable. |
| `orbits/propagation.py` | WGS72 SGP4, SI TEME states, archived-EOP ITRS states, error codes, signed age/past-vs-future policy, simultaneous satellites, exact-epoch LRU, Stage 5 `SatelliteState` interface | Functional. Fixed eager Satrec reconstruction on cache hits; retained source/name provenance in cached predictions and Stage 5 provenance; rejected Boolean cache sizes. |
| `orbits/time_frames.py` | Explicit UTC labels, archived leap/EOP inputs, UT1/polar motion validation, Astropy differential transformations, scoped global table restoration, predictive-EOP opt-in and leap policies | Functional. Added SI elapsed-time UTC shifting with archived coverage/error checks for diagnostic sweeps. |
| `orbits/visibility.py` | Geodetic local frame, geometric elevation/azimuth, range/range rate, configurable elevation mask | Functional; reused unchanged. |
| `tests/test_satellite_propagation.py` | 16 tests for published SGP4/frame references, velocity finite differences, leap/EOP failures, constellations, visibility, synthetic Doppler integration | All preserved and passing. The previously corrected decay-test epoch is unchanged in this stage. |
| `tests/data/orbits/` | Archived 80 Iridium NEXT and 14 ORBCOMM records, IERS/leap files, published SGP4 verification inputs/output and provenance manifest | Preserved. November data are suitable component fixtures, not October capture elements. |

The base navigation state, ECEF convention and right-multiplicative Hamilton quaternion convention are unchanged. No inertial, covariance, magnetic, barometric or correction implementation was replaced. The RF preparation parser and its immutable manifests/exports are unchanged.

### Added reusable diagnostics

[validation.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/src/honeywell_nav/orbits/validation.py) adds:

- `CandidateHypothesis`: explicit label, candidate NORAD catalog ID, hypothetical UTC epoch and provenance. It deliberately has no internal-Iridium-ID mapping.
- `assess_candidate`: reports missing, future-only or stale elements; it does not select a substitute or silently propagate outside policy. Success remains a candidate orbit, not a confirmed received identity. Structural/EOP errors propagate as errors.
- `range_rate_timing_sensitivity`: stationary-ECEF geometric range-rate derivative and ECEF velocity finite-difference diagnostic, without assuming any RF carrier.
- `compare_element_sets`: compares two distinct, same-catalog element sets at a common requested epoch. Output is disagreement, not an accuracy bound.

[validate_satellite_propagation.py](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tools/validate_satellite_propagation.py) reproduces the offline historical-request checks, November consistency/timing/visibility diagnostics and raw-source preservation check. Its outputs are under `docs/satellite_propagation_validation/`. The script performs no network calls, RF fits or EKF corrections. Its result files use exclusive creation; rerunning requires a separate output location or deliberate management of derived outputs, not changes to originals.

## 2. Orbital, frame and time conventions

### TLE and SGP4

Original 69-character element lines are retained without line terminators, with a SHA-256 over `line1 + newline + line2`. A file manifest separately fingerprints the full source file. Named and unnamed records are supported; an unnamed record receives a derived `NORAD <id>` display label, not a claimed RF identity. Repeated catalog IDs at different epochs are allowed. Names/catalog IDs are orbital catalog metadata; they are not decoded Iridium protocol IDs.

The implementation passes the two-part requested **UTC Julian date** to Python `sgp4` using **WGS72**, the model used by the verification data. Its output is **TEME**, not ECEF or J2000. Kilometers and kilometers/second are converted immediately to meters and meters/second. Nonzero SGP4 status and nonfinite states raise explicit errors. No Kepler-only approximation is substituted. Published implementation and verification cases are available from [Vallado et al., AIAA 2006-6753](https://celestrak.org/publications/AIAA/2006-6753/).

TLE signed age is `(requested TAI − element-epoch TAI)/86400`. The caller supplies a maximum absolute age and explicit permission for future-dated elements. Default operation uses elements at or before the request. Retrospective use of a nearby later element requires explicit opt-in and still obeys the age limit. The **three-day limit in these validation examples is a configured screening policy, not an experimentally established accuracy guarantee**. Age alone is not an orbit covariance model.

### TEME to ITRS/ECEF

For a time-dependent frame matrix A:

```text
r_E = A(t) r_T
v_E = A(t) v_T + A_dot(t) r_T
```

Here T is TEME and E is geocentric ITRS, used as the project's ECEF realization. A contains UT1-dependent sidereal rotation and polar motion. In a simplified intermediate rotating frame:

```text
r_PEF = R3(GMST82) r_T
v_PEF ≈ R3(GMST82) v_T − omega_E × r_PEF
```

Polar motion subsequently rotates the state and contributes its frame-rate term. Merely rotating `v_T` omits Earth-rotation transport and is wrong by hundreds of m/s for these geometries.

The production implementation supplies a `CartesianDifferential` to Astropy TEME and transforms to ITRS at the same requested epoch, preserving the velocity differential. This follows the library's Vallado-based TEME convention. See [Astropy's satellite-coordinate workflow](https://docs.astropy.org/en/stable/coordinates/satellites.html) and [TEME frame definition](https://docs.astropy.org/en/stable/api/astropy.coordinates.TEME.html). The independent rotation/transport check and numerical derivative tests below validate signs, units and frame-rate behavior rather than relying on a rotation-only implementation.

Geodetic observer coordinates use a WGS84 ellipsoid/local geodetic vertical. This does not change SGP4's WGS72 gravity constants. The navigation mechanization's constant Earth-rate approximation remains unchanged; orbital frame conversion uses archived Earth orientation. No quaternion conversion or attitude-state augmentation is needed here.

### UTC, UT1, TAI and Earth orientation

- `UtcEpoch` requires an explicit scalar `YYYY-MM-DDTHH:MM:SS[.fraction]Z`. Naive datetimes, unnamed numeric timestamps and arbitrary epoch fallbacks are rejected. Calendar/leap validity is checked against the archived inputs.
- Astropy/ERFA use **UT1 = UTC + DUT1** and archived polar motion. The code never substitutes UT1=UTC or zero polar motion when data are missing.
- TAI supplies continuous elapsed SI seconds, age and `FilterEpochMapping`; it distinguishes a UTC leap second from POSIX's ambiguous treatment. `shift_utc` likewise shifts SI elapsed time, rather than adding guessed UTC labels.
- SGP4 is deliberately rejected on leap-insertion days and when a request crosses a leap transition relative to its chosen TLE epoch. The standalone frame transformation supports valid leap-second labels. This explicit limitation avoids claiming a physically exact leap-aware SGP4 time integration.
- Missing/out-of-range/nonfinite UT1 or polar motion, expired request coverage and unavailable frame-derivative padding produce errors. Predicted EOP require `allow_predictive_eop=True`.
- Astropy downloads are disabled during operations. EOP/ERFA global tables are scoped/restored under a lock. Unrelated concurrent Astropy/ERFA operations outside this context in the same process must not mutate or depend on those globals.

**The supplied EOP snapshot reports predictive status for both tested October recording epochs and the November benchmark.** These diagnostics explicitly opt in. A strict observed-EOP-only context rejects them. This stage did not silently relabel predictions as measured final EOP. Better observed/final EOP should be archived for final historical validation.

At the unverified ten-minute anchor `2026-10-31T00:41:06.203Z`, this archive gives DUT1 approximately **−0.053851158 s**, xp **6.78837e−7 rad**, yp **1.54129e−6 rad**. This was checked using a generic frame vector, not a propagated October satellite. The archived leap file expires **2027-06-28**. See [frame/epoch diagnostics](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/frame_epoch_diagnostics.json).

### Cache and visibility

The bounded LRU caches only **exact epochs**, element hash, record source/name, and EOP/leap hashes. It does no interpolation: cache interpolation error is therefore zero, while orbit-model and frame uncertainty remain. Availability/age policies are checked even on cache hits. A Satrec is initialized once per distinct element hash and reused across epochs.

Visibility uses simultaneous ECEF geometry, an ellipsoidal geodetic up direction, unrefracted elevation, azimuth clockwise from north, and configurable minimum elevation. Range rate is `uᵀ(v_sat − v_receiver)`. It excludes terrain/building blockage, antenna patterns, spot-beam illumination and transmitter operating status. Above-horizon propagation does not establish reception. Light-time/retarded-position, higher-order relativistic effects and precise RF signal-path corrections are not included in this instantaneous first-order interface.

## 3. TLE provenance and offline inputs

Original input provenance remains in [archive_manifest.json](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tests/data/orbits/archive_manifest.json).

| Input | Source and epoch/use | SHA-256 |
|---|---|---|
| Original `iridium_next.tle`, 80 records | CelesTrak Iridium NEXT; epochs 2026-11-13 09:39:38.967840Z through 2026-11-14 10:15:46.240128Z | `876ec9c2982f88aff813463f3dfc212f58ec2402329932cf9400793e66731f85` |
| Original `orbcomm.tle`, 14 records | CelesTrak ORBCOMM; preserved November component fixture | `de809127c2ed0bb3f8fcbae3755ae6d5699b737f100531804c9d189c5f86ed53` |
| Additional Iridium snapshot, 80 records | Same CelesTrak endpoint; retrieved 2026-11-15 03:59:36.724250 UTC (November 14 local); only for November consistency tests | `5eb15e81c2318c8592728b30c7636224bc1c39c51f0c607c0c22f6858b64c9b9` |
| `finals2000A.all` | Archived `astropy-iers-data` 0.2026.11.9.0.35.9; explicit predictive-status policy | `f7c0e9e5033b92ecd2488cf20cdf015c8aa2229f3153eceafd17d862b19fc961` |
| `Leap_Second.dat` | Same archived distribution; Bulletin 72 / expiry noted above | `6cb6f5d4b819f2e568e25db4b0b26d89dedf031fdffb18bc94d40f4e94e268d7` |
| `SGP4-VER.TLE`, `tcppver.out` | Published Vallado verification data redistributed by sgp4 2.27; hashes in original manifest | Preserved and checked by regression tests |

The additional snapshot and its response metadata are archived in [additional_retrievals.json](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/additional_retrievals.json). **It was not used for October propagation.** Runtime propagation needs only these explicit local files and the installed dependencies; it performs no network retrieval.

## 4. Historical recording periods and identity evidence

The acquisition notes do **not** establish an exact hardware UTC capture start. The periods below distinguish written notes from conditional interpretations. Relative parsed times are preserved independently.

| Recording | Written start/duration | Conditional UTC if Minneapolis CDT | Available logged relative coverage |
|---|---|---|---|
| Five-minute | October 30, 18:59; 300 s | Minute start corresponds to October 30 23:59:00Z; start seconds remain unknown. A nominal minute-start 300 s interval ends October 31 00:04:00Z. | 1.3157617–299.1220986 s |
| Ten-minute | October 30, 19:41; 600 s | Minute start corresponds to October 31 00:41:00Z; start seconds remain unknown. Nominal interval ends 00:51:00Z. | 1.1856011–599.5061316 s |
| Ten-minute analyst hypothesis | Analyst chose `2026-10-31T00:41:06.203` | Candidate interval 00:41:06.203–00:51:06.203Z if the label means UTC; not hardware-authenticated | Same independent relative log |

Conditional start bounds within the written minute were also examined. Using CST rather than CDT shifts candidate origins by **+3600 s**; it is retained only as a wrong-timezone diagnostic, not adopted. The plot's fitted −0.1 s lag has an undocumented sign/origin convention and does not authenticate either recording start.

The original overhead-prediction PDF claims, assuming local CDT:

| Local October 30 time | Conditional UTC | Named spacecraft in the historical document | Catalog candidates from archived catalog names |
|---|---|---|---|
| 18:00 | October 30 23:00:00Z | IRIDIUM 172 | 43927 |
| 18:30 | October 30 23:30:00Z | IRIDIUM 118 | 42807 |
| 18:59:30 | October 30 23:59:30Z | IRIDIUM 126, 167 | 42809, 43931 |
| 19:00:25 | October 31 00:00:25Z | IRIDIUM 126, 167, 132 | 42809, 43931, 42961 |

These name/catalog candidates do not associate received bursts. The actual five-minute log contains internal IDs **67, 71** plus a rejected malformed ID-0 record. The ten-minute log contains **65, 72, 99** plus a rejected malformed ID-0 record. No internal-ID-to-NORAD mapping is supplied. In particular, the resemblance between internal 67 and the name IRIDIUM 167 is not sufficient identity evidence.

### Historical element retrieval attempts and blocker

Both ZIPs were rechecked without modification for `.tle`, `.2le`, `.3le`, `.omm`, text/config metadata filenames, and element-line patterns in the available scripts and Office XML. No original TLE lines were identified. The earlier audit's relevant PDF inspection likewise found figures/catalog numbers, not reproducible element records. Image-only content cannot be treated as a machine-readable complete TLE archive. The three MAT workspaces contain legacy IQ arrays without orbit variables. [ZIP recheck evidence](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/zip_tle_recheck.json).

The following alternative routes were investigated:

1. A direct Space-Track `gp_history` request for catalog 43931 over October 28–November 1 returned **HTTP 401 Unauthorized**. No authenticated session/export was available. Space-Track documents historical GP retrieval and efficient combined requests in its [API documentation](https://www.space-track.org/documentation).
2. CelesTrak's [historical archive](https://celestrak.org/NORAD/archives/) directs other historical periods to its [special data request form](https://celestrak.org/NORAD/archives/request.php). It requires requestor details, email delivery and CAPTCHA. No email request was submitted and no response elements were obtained.
3. Two bounded Wayback CDX queries for the Iridium NEXT text and GP endpoints failed certificate-chain verification in this session. TLS verification was not disabled. This is a local retrieval failure, not proof that historical captures do not exist.
4. Public historical-data mirror metadata were located. The first mirror's README/data service returned 401; an accessible fork exposed a schema of derived orbital fields, including float32 angles, but no original TLE lines. Date-filter attempts returned 422 or timed out. These metadata were not converted into invented original TLEs, assumed force-model metadata, or a historical trajectory. Their existence is a lead, not a validated replacement archive.

Retrieval URLs, UTC attempts, HTTP failures, bounded responses and available hashes are retained in `historical_retrieval_attempts.json`, `additional_retrievals.json`, `web_archive_attempts.json`, `public_fork_attempts.json`, `derived_metadata_retrieval.json` and `derived_filter_attempts.json` under the validation directory. **No contemporaneous original October 30 element set was successfully retrieved.** This is the explicit blocker to historical orbital/visibility/Doppler reproduction. It does not mean that the elements are globally unavailable.

### Comparison of identity/time hypotheses

The offline diagnostic evaluates five candidate catalog IDs (42807, 42809, 42961, 43927, 43931) against seven labelled time-origin hypotheses, plus the seven overhead claims: **42 requests**. All 42 report `blocked_only_future_elements`, with null predictions. The November snapshot's catalog-43931 element is approximately **14.37 days after** the five-minute minute-start hypothesis and **14.34 days after** the ten-minute analyst anchor. No age limit was relaxed and no future-element opt-in was used to manufacture an October pass.

[Historical hypothesis results](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/historical_hypotheses.json) preserve each candidate, origin assumption, available element epoch/source/hash and signed age. The hypotheses cannot presently be numerically ranked by historical elevation or Doppler. The published overhead claims remain **unreproduced**, rather than confirmed or contradicted by an inappropriate modern propagation.

## 5. NORAD 43931 comparison investigation

The archived `doppler_vs_tle_sat_norad_43931.pdf` reports **48 fitted observations**, fitted offset **−7 Hz**, fitted lag **−0.1 s** and **9 Hz RMS** near the five-minute location. The paired whole-pass figure shows predicted elevation/Doppler around the recording. Catalog 43931 is named IRIDIUM 167 in the available November archive; this is catalog metadata, not reception confirmation.

Reproduction is blocked by missing original element lines/epoch, fitted numerical observations, channel/carrier definitions, extraction/fit code, selection mask, precise capture origin and lag sign. The available gr-iridium logs have a 128 Hz received-frequency lattice and are not demonstrated to be the source of that finer-frequency fit. The separate custom-decoder summary also reports a different ID-71 count. No digitized plot points were promoted into raw RF observations.

A future comparison must test candidate spacecraft, UTC origin, sample-clock scale, nominal channel and LO/transmitter offsets jointly enough to expose ambiguity. Fitted timing/frequency nuisance parameters can improve a curve match without authenticating identity. Hold out observations and require independent decoded/beam/temporal evidence. Do not treat the 9 Hz in-sample residual as measurement sigma, prove position accuracy from it, or discard alternative associations simply because one fitted curve looks plausible.

## 6. Numerical validation and nonhistorical results

### Independent cases and frame-rate checks

| Verification | Result |
|---|---|
| Published Vallado near-/deep-space SGP4 vectors, 23 checked samples | Maximum component TEME differences **4.99841e−6 m**, **4.97259e−7 m/s** |
| Vallado Appendix C TEME-to-ITRF reference, using archived EOP | Maximum component differences **0.276974 m**, **0.000165984 m/s**; test limits 0.5 m and 0.01 m/s, not bit-identical paper EOP |
| Frame-only transformed-position central differences, ±0.1 / ±0.01 s | Maximum component velocity discrepancy **7.31647e−6 m/s** |
| Deliberately omitted frame-rotation transport | Velocity discrepancy **510.656 m/s** in the test geometry |
| Actual propagated Iridium/ORBCOMM position central differences, ±0.1 / ±0.03 s | Maximum component discrepancy **0.0197823 m/s**, below the 0.03 m/s test limit |
| Independent GMST82 + polar matrix and analytic Earth-rate transport check | Position agreement within **1e−7 m**; velocity within **0.003 m/s** |
| SI time shifts through the 2016 leap second; invalid/expired inputs | Passed; no silent timestamp substitution |
| Offline operations, missing/predictive EOP policy, cache revalidation/provenance, conflicting same-epoch TLEs | Passed |

Published vectors are external reference outputs, not values generated from this wrapper. They check numerical implementation agreement, not physical orbital accuracy. The actual-SGP4 derivative discrepancy is reported rather than hidden by claiming all reported orbital velocity is an exact derivative of sampled positions to arbitrary precision.

### November visibility benchmark — separate from recordings

At **2026-11-14T12:00:00Z**, site **45° N, 93° W, 250 m ellipsoidal height**, geometric minimum elevation **5°**, the archived fixtures predict:

| Constellation | Visible/total | Catalog IDs and elevation [deg] |
|---|---|---|
| Iridium NEXT | 4/80 | 42959: 7.322; 42963: 22.383; 43571: 8.028; 56729: 31.474 |
| ORBCOMM | 1/14 | 40086: 23.536 |

Elevation/azimuth also agree with an independent topocentric Astropy AltAz calculation with pressure zero. These are reproducible nonhistorical geometry results, not proof those satellites were received in October or November. [Visibility benchmark](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/november_visibility_benchmark.json).

### TLE-age consistency and timing sensitivity

The two November snapshots provide distinct elements for all 80 common Iridium IDs. They were propagated to **2026-11-14T21:31:10.921728Z**, explicitly chosen as one hour after the newest additional element epoch. No future elements are required at this common epoch.

- Older-element ages: **0.4690–1.4941 days**; newer-element ages: **0.0417–0.5715 days**.
- Same-epoch position disagreement: median **72.6636 m**, maximum **353.1320 m**.
- Maximum velocity-vector disagreement: **0.365309 m/s**; maximum absolute line-of-sight range-rate disagreement: **0.521346 m/s** for the stated test site.

| Catalog | Older/newer age [days] | Position disagreement [m] | Range-rate difference, newer minus older [m/s] |
|---|---|---:|---:|
| 43931 | 0.53005 / 0.04167 | 43.3095 | +0.038966 |
| 42809 | 1.44338 / 0.25732 | 353.1320 | −0.029439 |
| 42961 | 0.60273 / 0.18412 | 92.6031 | −0.010612 |

These are **TLE-to-TLE consistency measurements**, not independent orbit truth, calibrated covariances or worst-case error bounds. Two fits may share systematic errors. Different ages, satellite geometry, maneuvers and fitting effects are confounded; the scatter is not a fitted universal age-error law. In particular, these short-age November comparisons do not justify extrapolating backward 14 days to October. [Element disagreement results](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/november_element_disagreement.json).

![November-only consistency and timing diagnostics](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/november_validation_sensitivity.png)

For a separately selected, above-horizon November candidate **43925** at that common epoch, the stationary-site geometric range-rate derivative is **25.31661 m/s²**, and the fractional geometric-shift derivative is **−8.44471e−8 s⁻¹**. A local 0.1 s time error therefore changes range rate by approximately 2.53 m/s in this example. Frequency impact remains symbolic:

```text
delta_z_Hz ≈ -(f0/c) * range_rate_time_derivative * delta_t
```

No f0 is inferred. The finite sweep uses ±0.1, ±1, ±6.203 and ±60 s; the local derivative must not be extrapolated across an hour. Neither these sensitivities nor this chosen geometry describe the missing historical 43931 pass. Test-site height 250 m is an explicitly labelled ellipsoid-height assumption, not an authenticated antenna datum. [Timing sensitivity results](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/november_timing_sensitivity.json).

## 7. Test results and reproducibility

**151 tests passed in 60.912 s**. This includes all previous 140 tests and **11 new Stage 6 completion tests**. [Full regression log](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/stage6_regression_tests.txt), [new tests](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/tests/test_orbit_completion.py).

New tests cover Satrec reuse, provenance-safe cache hits, LRU eviction and policy revalidation, conflicting archive elements, strict candidate metadata, explicit SI/leap shifts, missing/future/stale historical blocking without a propagation call, timing-derivative refinement, actual distinct-element comparisons and independent frame rotation/transport. The existing synthetic Doppler experiment still uses real propagated November trajectories with **explicitly hypothetical carriers and independently generated synthetic measurements**. It is not real-recording correction or experimental navigation accuracy evidence.

The existing covariance tests continue to report their roundoff-scale negative eigenvalues; no clipping or arbitrary covariance repair was introduced. No failed test was removed or threshold loosened in this stage.

Execution environment: Python 3.14.7; NumPy 2.5.4; SciPy 1.18.1; sgp4 2.27; Astropy 8.0.2; pyerfa 2.0.1.5; Matplotlib 3.11.2. Dependencies remain additive through `requirements-covariance.txt`, `requirements-orbits.txt` and the plotting requirements. Production base imports do not force orbit dependencies into earlier stages.

```python
from honeywell_nav.orbits.tle import load_tles, select_tle
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames, UtcEpoch
from honeywell_nav.orbits.propagation import OrbitPropagator

frames = ArchivedTimeFrames(
    "tests/data/orbits/finals2000A.all", "tests/data/orbits/Leap_Second.dat",
    allow_predictive_eop=True,  # Explicit policy; inspect returned status.
    provenance="archived inputs with hashes in archive_manifest.json",
)
records = load_tles("tests/data/orbits/iridium_next.tle", source="archived CelesTrak snapshot")
epoch = UtcEpoch("2026-11-14T12:00:00Z")  # Explicit component benchmark, NOT capture epoch.
record = select_tle(records, 43931, epoch, frames)
prediction = OrbitPropagator(frames, maximum_tle_age_days=3).propagate(record, epoch)
```

Run `python -m unittest discover -s tests -v` with the stated dependencies. The offline validation script requires the archived additional snapshot, not a live endpoint. Both ZIPs and the root IQ were fingerprinted against the immutable Stage 5.5 manifest using streaming reads; **all complete-file hashes, sizes and modification timestamps matched**. [Raw-source preservation](/C:/Users/vardh/OneDrive/Documents/HoneywellEKFS/docs/satellite_propagation_validation/raw_source_preservation.json). No full IQ recording was loaded into RAM or decoded in this stage.

## 8. Requirements before real Doppler-to-EKF integration

1. Obtain original or independently provenance-verified historical elements around **October 28–November 2, 2026**, covering both UTC recording intervals. Prefer bracketing sets for all plausible Iridium candidates, including operational-status alternatives. A practical minimal candidate export includes 42807, 42809, 42961, 43927 and 43931; it does not exhaust possible sources. Preserve original lines, retrieval source, element epochs and hashes. Do not reconstruct absent original lines from low-precision plotted/derived parameters and label them original TLEs.
2. Archive suitable observed/final EOP and leap data, or explicitly justify predictive EOP uncertainty. Confirm the actual RF first-sample UTC, timezone, counter/sample-clock scale, dropouts and timing uncertainty. The analyst's fractional origin and fitted lag are hypotheses until authenticated.
3. Recover the original 43931 numerical observations, decoder/extractor and fit code, nominal-channel definitions and fit mask. Reproduce historical overhead predictions and then compare alternative identities/time origins with withheld observations. Keep Iridium internal IDs, spacecraft names and NORAD IDs in separate fields until independently associated.
4. Establish RF sign, nominal f0 per burst, tuner/LO/digital shifts, transmitter offsets and receiver oscillator architecture/stability. Characterize measurement uncertainty and correlations, including timing and orbit errors. No arbitrary carrier, transmitter prior or Hz² covariance should fill missing evidence.
5. Address orbit uncertainty as correlated measurement/model error and retain receiver/transmitter and existing barometer Schmidt cross-covariances. The mandatory `orbit_uncertainty_policy` text in the adapter records a policy description; it does **not** itself implement a satellite-state covariance model or certify association.
6. Recheck observability using actual satellites, times, channel associations and nuisance priors before claiming position/velocity/clock recovery. Validate light-time and higher-order RF effects at the required precision. Obtain synchronized antenna/IMU geometry and independent ground truth before experimental navigation claims.
7. Benchmark the complete hardware/navigation timing path before claiming the 200 ms latency target. Offline numerical tests and exact-epoch caching do not establish end-to-end real-time latency or 500 m navigation accuracy.

The completed orbit software and its offline tests are ready for use with defensible inputs. **Historical validation is still blocked at the data/provenance layer**, with the rejected requests and unsuccessful retrieval routes documented rather than replaced by a synthetic October result.
