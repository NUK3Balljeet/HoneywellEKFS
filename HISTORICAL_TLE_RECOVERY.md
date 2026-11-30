# Historical TLE recovery for October 30, 2026

No authentic October 29–31 NORAD 43931 element set has been recovered. No replacement current, March, April or November TLE was used. Accordingly this stage computes no new satellite prediction or orbital fit.

## Local and public evidence

The existing Stage 9.1 archive audit (`docs/october_doppler_recovery/archive_scan_v3/scan.json`) found no original October elements in the local archives. The original comparison's exact TLE, orbital epoch and provenance remain missing. An October-epoch TLE is necessary for an independent reconstruction, but cannot by itself prove which elements the previous team used.

`tools/retrieve_october_tle_evidence.py` made bounded, unauthenticated requests on **2026-11-17 at 10:37:06–10:37:07 UTC**. Original response bytes, hashes, statuses and failures are retained under `docs/independent_iridium/tle_retrieval_v1/`; see `retrievals.json`.

| Source | Observed result |
|---|---|
| [Space-Track GP history](https://www.space-track.org/documentation) for catalog 43931, October 29 through November 1 bound | HTTP 401, empty response; authentication required |
| [CelesTrak historical archives](https://celestrak.org/NORAD/archives/) | HTTP 200; instructions, not orbital records |
| [CelesTrak Special Data Request](https://celestrak.org/NORAD/archives/request.php) | HTTP 200; requires user details and CAPTCHA |
| [Public bulk archive linked by Space-Track](https://ln5.sync.com/dl/afd354190/c5cd2q72-a5qjzp4q-nbjdiqkr-cenajuqu) | HTML shell retrieved; read-only browser inspection showed 29 items, latest annual archive `tle2025.txt.zip`, modified January 7, 2026; no 2026 annual file displayed |
| Wayback CDX query for the October Iridium GP endpoint | TLS certificate-chain failure; verification was not disabled |

Public bulk inspection occurred November 17; its exact observation time was not logged. It establishes only what that listing displayed, not global unavailability. No login, credential collection, request-form submission or public bulk download occurred. No response yielded an accepted 43931 TLE. Archived response SHA-256 values are in the machine-readable manifest, including the empty 401 response hash.

## Manual acquisition instructions

Use your own authenticated browser at Space-Track; do not put credentials in scripts or reports. After signing in, request GP_HISTORY for NORAD_CAT_ID 43931 and epochs October 29–31, 2026, ordered by epoch ascending. This is the exact unauthenticated query attempted (the November 1 boundary broadens retrieval; retain and filter epochs explicitly):

```text
https://www.space-track.org/basicspacedata/query/class/gp_history/NORAD_CAT_ID/43931/EPOCH/2026-10-29--2026-11-01/orderby/EPOCH%20asc/format/tle
```

Save the original response bytes as a new file, retaining every returned set. Record service URL, retrieval UTC, export format and SHA-256, without session cookies or credentials. Requesting JSON instead can preserve creation/provenance fields; retain it alongside an original TLE export. The current validation helper accepts two-line or named three-line TLE text, not arbitrary GP JSON. Each element line must retain its 69 characters, checksum and original numeric fields.

Alternatively, complete CelesTrak's Special Data Request yourself: catalog **43931**, start **2026-10-29**, end **2026-10-31**, historical two-line/three-line elements, with original epoch and provenance. The form requests your name, email and CAPTCHA; no request was sent on your behalf. Preserve the received attachment bytes and provenance separately from any converted representation.

Expected TLE epoch days are **26302.x, 26303.x or 26304.x**, not invented example orbital elements. Obtain all available sets around the capture rather than a single convenient fit. Exact historical reproduction additionally requires the actual element set used by the team. A dated protocol-ID-to-NORAD source and capture UTC are separate requirements; an element file alone does not identify a received burst.

Validate an obtained original file locally:

```powershell
$env:PYTHONPATH = "$PWD\.audit_dependencies;$PWD\src"
python -B tools/validate_october_tle.py --tle path/to/original.tle --source "Space-Track GP_HISTORY, retrieved YYYY-MM-DDTHH:MM:SSZ" --output docs/independent_iridium/manual_tle_validation.json
```

`tools/validate_october_tle.py:19` uses the existing strict TLE parser, checks catalog 43931 and October 29–31 epochs, preserves input/element hashes, and explicitly leaves authenticity and navigation admission unresolved. Checksums and plausible epochs establish syntax, not authenticity. November rejection is regression-tested; no invented October positive fixture was introduced.

## Once authentic elements arrive

Keep each original set and its retrieval evidence immutable. Verify catalog, checksum, orbital epoch, source creation metadata where supplied and applicability to the independently anchored capture. Use the existing `OrbitPropagator` and its element-age policy, SI ECEF positions/velocities, Earth orientation and leap-second requirements. Record whether Earth orientation is predictive; do not relax policy silently. Compare plausible neighboring authenticated element sets as an orbital sensitivity check, rather than selecting the one with the best residual. Resolve the protocol identity and clock evidence before calling a fit a NORAD 43931 comparison.
