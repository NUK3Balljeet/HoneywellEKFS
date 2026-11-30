# Minimum remaining evidence

## Exact historical reproduction

- [ ] Original Nils 52-decoded /222-burst intermediate output, including the 48 SAT 67 rows at full precision, IQ sample indices, frequency estimator outputs and bit/FEC/quality flags. Figure-level48-member class is recovered; original row mask is not.
- [ ] Original MATLAB decoder/frequency estimator, `iridium_predict.m`, helpers, fitter, configuration and MATLAB/toolbox versions. PDF metadata identifies R2026b, not the source revision.
- [ ] Exact first-sample UTC used for the five-minute fit, timestamp event definition and sample-clock mapping; five-minute 18:59 note has no seconds/timezone declaration.
- [ ] Original NORAD 43931 TLE/GP file actually used, source/hash/retrieval time, element epoch, propagation constants and archived Earth-orientation/leap inputs. Obtain contemporaneous October 29–31 history for a separate independent reconstruction.
- [ ] Original f0/channel assignment and applied RF/digital corrections; confirm the companion1626270833.333333 Hz reference is the historical fitter's reference.
- [ ] Original objective, weights/loss, parameter vector, selection/rejection criteria, bounds and lag convention. Resolve `prediction(t+lag)` versus `prediction(t-lag)` and whether -7 Hz was added to predicted or subtracted from measured values.

## Independent extraction and ES-EKF admission

- [ ] Acquisition command/software/device identity; uint8 packing/IQ order/conjugation; Fs/tuner settings, actual clock scale, digital shifts, gain/AGC and sample-loss evidence.
- [ ] Data-driven burst and unmodulated-prefix segmentation with validated filter transients, frequency-estimator bias and interval sensitivity. Current candidates use figure-derived times and remain conditional.
- [ ] Corrected decoded bits, packet/channel validation and dated protocol-ID -> spacecraft -> NORAD association independent of a Doppler fit; do not map SAT 67 by adding100.
- [ ] Receiver oscillator/reference evidence and transmitter fractional-frequency priors; separate known calibration corrections from states still estimated.
- [ ] Timestamp, estimator, orbit, position and calibration uncertainties, including shared/correlated terms, and independent held-out residual/NIS checks. Neither9 Hz historical RMS nor13.38 Hz IQ/figure difference is a noise model.
- [ ] Certified observation contract with source hash/sample interval, unique acquisition ID, signed received-minus-confirmed-nominal Hz, UTC/filter mapping, satellite SI ECEF state, full Hz² covariance and validity reasons.
- [ ] Offline replay through existing measurement validation; retain all NIS/conditioning/freshness/duplicate gates, oscillator/transmitter/barometer cross covariance and initialization train/holdout and posterior handoff. Reused measurements remain consumed.

Recovered now: four original analysis PDFs, full five-minute IQ hash/CRC,48 approximate plotted observations/residuals, matching decoded167 figure membership,41 ordinary-log correspondence candidates,48 new conditional IQ frequency estimates, companion channel-reference arithmetic, archive/attachment inventory and focused regression tooling. No external request was sent and no real observation was admitted.
