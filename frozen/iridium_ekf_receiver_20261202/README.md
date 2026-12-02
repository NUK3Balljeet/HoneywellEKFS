# Stationary Iridium receiver

Unzip the handoff and open a terminal in the directory containing `run_receiver.py`. With Python 3.10 or newer, install the dependencies once with `python -m pip install -r requirements.txt`. Run each new decoded recording with one command. Supply its directory and the public Iridium OMM CSV for the time of capture.

```sh
python run_receiver.py "path/to/decoded recording" --orbits "path/to/iridium_omm.csv"
```

The receiver writes `fixes.csv` inside the recording directory. Add `--output "path/to/new-file.csv"` to choose another destination. It preserves existing files. The same waveform measurements, integrity covariance and late-packet policy run every time. The command accepts no filter tuning parameters.

**Try the included recording** from the extracted directory:

```sh
python run_receiver.py "runs/windows_live_20261130_170414_f72465" --orbits "tle/tle11_30_26.csv" --output "first-replay.csv"
```

Score that example with `python analysis/score_filter.py 1130 first-replay.csv`. The expected final error is 416 m and the worst error in the scoring window is 491 m.

The original report preserves its scoring-time source hashes. This handoff adds a directory-based input adapter and latency audit. The adapter reproduced all 5,385 archived rows byte for byte across the three captures. The ZIP's `SHA256SUMS.txt` identifies the delivered files.

## What a new recording must contain

Use the team's decoder export for a continuous, stationary capture. Keep the following seven files together. The example capture supplies the exact headers, units and row ordering. The orbit file is a CelesTrak-style OMM CSV accepted by `sgp4.omm.initialize`. Plain two-line TLE text and raw IQ need upstream conversion or decoding.

| Input | Fields the receiver uses |
|---|---|
| `capture.utc_model.json` | Coarse sample-zero UTC in Unix nanoseconds, nominal sample rate in samples/s, recorded sample count. Capture ID identifies the historical Nov 29 startup exception. |
| `capture.blocks.csv` | Contiguous `first_sample_index` and `num_samples` from sample zero to the end. The last sample of a frame becomes available at the end of its block. |
| `decoded_ira_review.csv` and `ira_seed_events.csv` | One matching row per `demod_id`, in order. Required observations include correlated unique-word sample time, exclusive burst stop, RF frequency and offset, radio ID, spacecraft XYZ and decode quality, same-packet spacecraft-to-OMM match and decoder availability. |
| `decoded_ims_review.csv` and `all_demodulated_frames.csv` | Paging group, block, frame, timestamp, completeness and matching frame ID. The all-frames table also supplies unique-word timing, burst stops, direction, access-code status and frequency for Channel 3. |
| `channel3_measurements.csv` | Candidate ID, RF centroid time/frequency, coherent-pilot quality and availability. This table supplies pilot detections in the Channel 3 and Channel 7 bands. |

Use sample-relative seconds and retain the difference between RF time and decoder availability. Supply each packet table in the order produced by the decoder. A header-only table is valid when that stream had no detections. Split captures with recorded sample-clock discontinuities into independently anchored, continuous exports. The historical November 29 capture starts at 260.6 s because of a known startup loss. Fresh captures start at zero. File or folder names do not select a preset.

**Operating assumptions.** The fixed cold start is 45° N, 93° W with 20 km uncertainty on each horizontal axis and 336 m ellipsoidal height. Use a stationary capture consistent with that Twin Cities prior and height. The clock assumes the documented Era 3 grid, a coarse capture epoch in the correct paging ambiguity interval, and acquisition-group paging. A capture outside those assumptions needs separate validation. The code can run on an arbitrary folder name; accuracy on a new site or receiver has yet to be demonstrated.

**Reading the output.** Each integer-second row contains `time_s,lat_deg,lon_deg,sigma_e_m,sigma_n_m,cov_en_m2`. Before usable navigation measurements arrive, rows repeat the regional prior. The command reports the satellite IDs processed and the number of full-slot clock anchors. A one-second row by itself does not establish convergence. The official scorer contains references for the three historical runs. Keep any new surveyed reference outside the navigation inputs and use it only after saving the trajectory.

## Handoff files

| To check | Open |
|---|---|
| Filter states, update cycle and numerical settings | [One-page filter description](handoff_docs/FILTER_DESCRIPTION.pdf) |
| Decisions informed by the November runs, inherited constants and unknown provenance | [Settings inventory](handoff_docs/SETTINGS_PROVENANCE.md) |
| Complete experiment, original baselines, synthetic trials and stress tests | [Full challenge report](CHALLENGE_06_RESULTS.md) |
| Scored fixes and claimed uncertainty | [Official scores](analysis/convergence_results/waveform_integrity/official_scores.txt) · [Error plot](analysis/convergence_results/waveform_integrity/roof_error.png) |
| C++ interface, target-machine acceptance tests and the 200 ms budget | [Port plan](handoff_docs/CPP_PORT.md) · [Packet latency by stream](handoff_docs/packet_latency.csv) |
| Why November 29 missed and how to test whether better geometry helps | [Diagnosis and proposed recording](handoff_docs/NOV29_AND_NEXT_RECORDING.md) |
