# One-hour 5 MHz reference analysis and provisional EKF profile

Authoritative analysis: this `_analysis_20261125_v2` directory. The sibling
without `_v2` is preliminary and did not isolate the phase disturbance.

The operator explicitly authorized treating this HF result as a provisional
1.6 GHz receiver calibration. This is a relative measurement against an
uncalibrated function generator, not an independently verified SDR specification.

## Recording and quality checks

Source: `../function_generator_5MHz_20261125_175400_14b74f/`.

| Check | Result |
|---|---:|
| Saved duration at nominal sample rate | 3600 seconds |
| Complex samples saved | 8,640,000,000 |
| Raw bytes | 17,280,000,000 |
| Center / sample rate / input | 4.5 MHz / 2.4 MS/s / direct Q |
| Tone health checks passing | 3470 / 3470 |
| ADC rail bytes, all raw samples examined | 0 |
| Software callback index discontinuities | 0 |
| Callback blocks | 65,918 |
| Maximum processing lag | 0.484525 seconds |
| Delivery-clock monitor error rows | 0 |
| Endpoint host-minus-nominal-sample elapsed | -29.4500 ms |
| Largest persistent delivery discrepancy | 29.5281 ms; below 100 ms engineering guard |
| Phase disturbances over 0.25 rad per 100 us | 1 |

The final USB callback delivered 4096 more samples than the target. Only the
target-length prefix was saved; the original sidecar retains both counts. This
is expected final-callback handling, not a gap within the recording.

Raw SHA256:
`CF12F7D6061A3259AED97CC071BCC8012C77E17D70E9EC76376B4C30326CCCD2`.
Original raw and sidecar files were not edited. Hashes are in `raw_sha256.csv`
and `input_sidecar_sha256.csv`.

These checks do not establish absolute UTC accuracy or hardware sample
continuity. Callback delivery clocks are not a calibrated RF frequency
reference. The HF tuner is bypassed, so the requested 40 dB tuner gain does not
represent effective HF gain. Bias tee was off; AGC and PPM correction were off.

## Measured relative frequency behavior

The full-hour mean reported frequency error is **-26.2218710 Hz at 5 MHz**, or
**-5.24437420 ppm**. It begins near -5.061 ppm, moves down toward -5.28 ppm,
then partially reverses. This warm-up-like behavior cannot be attributed to
either instrument without an independent reference and temperature/power-on data.

| Interval / estimate | Fractional drift, 1/s |
|---|---:|
| First 30 minutes, linear fit | -6.25432442e-11 |
| Second 30 minutes, linear fit | +4.36788477e-12 |
| Entire hour, linear fit | -7.64998140e-12 |
| Final five minutes, local linear fit | -1.00443655e-11 |

There is no single stable drift rate demonstrated by this recording. Fitting a
line to the first half and extrapolating it through the second half gives
**0.585655 Hz RMS** prediction error. Holding the last first-half frequency
constant gives **0.0512166 Hz RMS**, about eleven times smaller. A measured local
drift is an initial estimate that must remain free to evolve, not a correction
to lock permanently into the receiver or extrapolate across days.

## Unexplained phase disturbance

At sample coordinate **3,736,749,600**, time **1556.979 s**, a 100 us coherent
window crosses a 2.02821 rad phase increment. Independent 10 us coherent detail
fits show a persistent **0.329217-cycle** phase step. Local frequency before and
after is approximately -26.4051 and -26.4062 Hz, respectively. Amplitude remains
present. It occurs 17,952 saved samples into a software callback, rather than at
its start. The operator reports no generator, cable or SDR adjustments.

Its cause is unresolved. It is not proof of USB loss or generator instability.
The original capture remains untouched. Seconds **1554 through 1558 inclusive**
are explicitly excluded from the continuous-phase noise likelihood. The nuisance
phase/frequency/drift fit restarts diffusely after the exclusion, with 60 seconds
of settling omitted from its likelihood. The all-sample frequency curve retains
the disturbance. Allan curves show both all-data results and intervals that do
not cross the flagged window. See `phase_step_events.csv`,
`phase_event_summary.csv`, `phase_event_detail.csv`, `excluded_phase_windows.csv`
and plot 07. The persistent phase step is not absorbed silently into oscillator Q.

## Conditional oscillator model and process noise

The existing EKF model remains:

```text
epsilon_dot = d + w_epsilon
d_dot       = w_d
E[w(t) w(t')^T] = diag(q_epsilon, q_d) delta(t-t')
```

Characterization uses a separate three-component linear phase/frequency/drift
model solely to fit the raw tone's phase. Its exact continuous-to-discrete
covariance integrates the two frequency driving noises. Phase is a nuisance
quantity in this analysis; it is NOT an extra EKF state.

| Quantity | Estimate | Interpretation |
|---|---:|---|
| Full usable-data q_epsilon | 3.17731294e-19 1/s | Relative, conditional process-model fit |
| Full usable-data q_d | 2.24936530e-22 1/s^3 | Relative, conditional process-model fit |
| q_d profile upper sampled point | 4.0e-22 1/s^3 | Beyond delta(-2 log L)=3.841; conditional approximation |
| First-half fitted q_d | 4.48807382e-22 1/s^3 | Larger early drift variation |
| Second-half fitted q_d | approximately zero | Boundary-like result; not proof drift noise is absent |
| Fitted phase observation variance | 5.37031796e-6 cycles^2 | Laboratory estimator noise; NOT satellite Doppler R |
| Normalized innovation SD, full fit | 0.999751 |
| Held-out normalized innovation SD, first-half fitted model | 0.953796 |

Models without either driving term were also fitted; results and likelihoods
are in `noise_model_fits.csv` and `drift_noise_profile.csv`. The full-hour model
prefers both terms. Early and late drift noise differ strongly, and innovation
autocorrelation remains, including about -0.134 at three seconds. A normalized
SD near one alone does not validate the model. Likelihood intervals are
conditional diagnostics, not unconditional coverage guarantees or a calibrated
manufacturer specification.

`allan_deviation.csv` uses overlapping second differences of one-second phase
samples, with nominal time spacing. Long averaging times have few independent
intervals even when the overlapping-term count looks large. Only 241 clean
overlapping terms survive at 900 seconds; that point is especially weak.

The mean within-second SD of nonoverlapping short frequency regressions is
**0.803565 Hz at 5 MHz**. These use twenty 100 us coherent phase samples, spanning
1.9 ms between phase centers. They differ from the satellite estimator's filter,
duration, modulation and SNR. They must not be substituted for the current
100 Hz satellite Doppler standard deviation.

## Initialization covariance and selected deployment values

The final 300-second fit, evaluated at capture end, gives:

```text
epsilon_end = -5.2484590723438594e-6
d_end       = -1.0044365484823976e-11 1/s

Conditional fit covariance at capture end, [epsilon,d]:
[ 2.9276615378354039e-18   1.5053524351536678e-20 ]
[ 1.5053524351536678e-20   1.2169795801682711e-22 ]
```

The covariance uses Newey-West/HAC residual weighting through 60 seconds and
propagates the fitted center/slope covariance to the capture end. It is an
approximate within-record fit uncertainty, not a future power-cycle prior.
Generator systematic error, HF-to-RF transfer error, power-cycle repeatability,
temperature and calibration reuse error are unbounded by this experiment.

The selected provisional deployment profile therefore uses the measured local
means and an explicitly conservative empirical Q envelope, while retaining the
old broad engineering P0 floors:

| EKF input | Active value | Origin |
|---|---:|---|
| epsilon_0 | -5.2484590723438594e-6 | Final-five-minute fit at capture end |
| d_0 | -1.0044365484823976e-11 1/s | Final-five-minute local slope |
| q_epsilon | 3.1773129388971288e-19 1/s | Maximum of full/first/second-half fits |
| q_d | 4.488073817207852e-22 1/s^3 | Maximum of full profile upper point and half-record fits |
| P0 epsilon variance | 3e-12 | Retained engineering floor; sigma 1.73205 ppm |
| P0 drift variance | 1e-16 1/s^2 | Retained engineering floor; sigma 0.01 ppm/s |
| P0 epsilon/drift covariance | 0 | Retained independence assumption |

These P0 floors are not measured bounds. We deliberately do not replace them
with the much smaller conditional fit covariance. One recording cannot establish
full 18-state initialization covariance or uncertainty across power cycles.

The startup bias corresponds to approximately **-8.53 kHz at 1625.8 MHz** under
the provisional fractional-error transfer. This is much larger and opposite in
sign to the reference-conditioned positive oscillator fits from the earlier
satellite experiments. Those fits are themselves confounded by geometry,
transmitter and timing/model errors. The disagreement is unresolved: this
experiment does not independently establish absolute L-band oscillator bias.

## Integration and operational behavior

Active selection is in `LEO_INS_EKF/config/stationary_windows_live.ini`:

```ini
oscillator_calibration_file=rtl_sdr_hf_provisional_20261125.ini
```

The file path resolves relative to the settings file, so it works independent of
the terminal working directory. `config/OscillatorCalibration.h` validates the
profile, copies the complete stationary diagonal covariance into full P0,
replaces only its oscillator block and overrides only the two oscillator means
and two driving PSDs. It refuses an existing explicit full P0 rather than
silently merging conflicting covariance specifications. The actual profile and
all provisional status flags are written to each run's `test_assumptions.txt`.

The means are reused at the FIRST EKF initialization. There is no automatic
extrapolation from this recording's UTC to a later run or across power cycles.
The existing EKF subsequently evolves and updates both states normally. The
profile is not a real-time temperature calibration or hardware PPM correction.

The generic legacy profile and configurations without the new key keep their
old numerical parameters. Removing this key selects the legacy profile again.
The pre-change live settings are preserved as `original_stationary_windows_live.ini`.
No old recording, original replay configuration or stored result was rewritten.

The 19 nominal / 18 error representation, shared C++ EKF/Doppler/orbit/DSP math,
satellite Doppler sigma/gates, reference-position handling, sample UTC/index
mapping and 1625.8 MHz satellite center are preserved. The new profile loader
uses portable C++17 facilities and no Windows-only APIs or network access.
Linux/Pi compilation and L-band field convergence have not been demonstrated by
this Windows calibration. See `VALIDATION.md` for executed checks.

## Reproduction and artifacts

From the handoff root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\BUILD_WINDOWS_HF_ANALYSIS.ps1
.\windows_sdr\rtlsdr\bin\analyze_hf_reference.exe `
  .\iridium_pipeline\results\function_generator_5MHz_20261125_175400_14b74f `
  .\iridium_pipeline\results\NEW_ANALYSIS_DIRECTORY
```

Plot the C++ CSV outputs using `windows_sdr/analysis_tools/plot_hf_reference.py`.
Python is used only for plotting. The analyzer refuses an existing directory in
its ordinary capture-analysis mode; explicit `--fit-existing` recomputes derived
fit files only. It does not edit the input capture or install a deployment file.
The generated profile was explicitly copied into config for this experiment.

Plots: 01 frequency/bias; 02 local drift and short-window noise; 03 Allan
deviation; 04 held-out prediction; 05 process-model innovations; 06 signal
quality; 07 unexplained phase step. Numeric quantities are in `estimates.csv`;
local and full fits in `linear_fits.csv`; original sample index/timing checks in
`timing_audit.csv`.

Frequency stability is relative to a reference and depends on averaging time;
see [NIST's discussion of oscillator measurements](https://tf.nist.gov/phase/Properties/one.htm).
Allan stability statistics distinguish correlated frequency noise from ordinary
sample variance; see [NIST's metrology examples](https://tf.nist.gov/seminars/example_questions.htm).
