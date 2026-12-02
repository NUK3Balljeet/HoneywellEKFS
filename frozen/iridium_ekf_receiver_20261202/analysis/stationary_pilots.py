"""Pair a decoded Channel 7 IRA with a phase-coherent pilot of the same burst."""
from collections import deque
from dataclasses import dataclass, replace

import numpy as np

from analysis.stationary_inputs import Event, _rows
from analysis.stationary_tones import AugmentedInputs, CHANNEL7, FRAME


@dataclass(frozen=True)
class PilotIRA(Event):
    carrier_time_s: float = 0.0
    has_pilot: bool = False
    decoder_hz: float = 0.0
    pilot_hz: float | None = None
    pilot_time_s: float | None = None
    rf_sigma_hz: float = 20.


def quadratic_contrast(group):
    """Return the RMS-normalised frequency residual at the central epoch.

    The centre is predicted by a least-squares quadratic fitted to the other
    four points. Keep at most three beam cycles of data and reject ill-conditioned
    extrapolations (absolute interpolation weights above two). These numerical
    design rules apply to every satellite and date; no site enters this stencil.
    """
    t = np.asarray([p.time_s - group[2].time_s for p in group])
    if np.ptp(t) > 3*4.32 or np.any(np.diff(t) <= 0):
        return None
    index = np.asarray([0, 1, 3, 4])
    design = np.column_stack((np.ones(4), t[index], t[index]**2))
    coefficients = np.linalg.pinv(design)[0]
    if np.max(abs(coefficients)) > 2:
        return None
    w = np.insert(-coefficients, 2, 1.)
    w /= np.linalg.norm(w)
    flag = np.asarray([p.has_pilot for p in group])
    residual = w @ [p.decoder_hz for p in group]
    return residual, w[flag]@w[flag]


class CarrierNoise:
    """Running class RMS of previous short-arc residuals. No receiver-state input."""

    def __init__(self):
        # Start each class with a single pseudo-observation at the challenge
        # Section 7.2 Doppler scale. Use population means thereafter.
        self.squares = [20.**2, 20.**2]
        self.counts = [1, 1]
        self.tracks = {}

    def sigmas(self):
        return np.sqrt(np.divide(self.squares, self.counts))

    def learn(self, e):
        track = self.tracks.setdefault(e.sat, deque(maxlen=5))
        track.append(e)
        if len(track) == 5:
            contrast = quadratic_contrast(track)
            if contrast is not None:
                residual, _ = contrast
                key = int(track[2].has_pilot)
                self.squares[key] += float(residual**2)
                self.counts[key] += 1


class PilotInputs(AugmentedInputs):
    """Retain one RF observation per physical IRA, with an optional pilot replacement.

    Candidate arrival is bounded by waiting at most one frame after IRA
    availability. FIFO release preserves the baseline packet order. Holding a
    subsequent event behind a pending IRA cannot add more than a frame of lag.
    Default mode annotates the decoder RF with the independent detection flag.
    """

    def __init__(self, *args, replace_carrier=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.replace_carrier = replace_carrier

    def _pilots(self):
        last_ready = self.start_s
        for row in _rows(self.folder/'channel3_measurements.csv'):
            if row['quality_flag'] != 'PASS_TONE_COHERENCE':
                continue
            t = float(row['time_s'])
            f = float(row['rf_frequency_hz'])
            if t < self.start_s or abs(f-CHANNEL7) > 45000:
                continue
            ready = float(row['available_s'])
            if ready < max(t, last_ready):
                raise ValueError('Noncausal Channel 7 pilot timestamp')
            last_ready = ready
            yield ready, t, f

    def events(self):
        raw = self._pilots()
        next_pilot = next(raw, None)
        recent = deque()
        noise = CarrierNoise()
        last_release = self.start_s
        for event in super().events():
            release = max(last_release, event.available_s + (FRAME if event.kind == 'ira' else 0.))
            last_release = release
            while next_pilot is not None and next_pilot[0] <= release:
                recent.append(next_pilot)
                next_pilot = next(raw, None)
            # Bound storage to one beam cycle by decoder availability. Cadence
            # and bands are fixed by the air interface, independent of duration.
            while recent and recent[0][0] < release - 4.32:
                recent.popleft()
            if event.kind != 'ira':
                yield replace(event, available_s=release)
                continue
            # These sample-epoch bounds are the same as the independently
            # validated UW/pilot relation in stationary_tones. No RF agreement
            # threshold is imposed beyond the receive-band restriction above.
            pairs = [p for p in recent if .0008 <= event.time_s-p[1] <= .00185]
            pair = pairs[0] if len(pairs) == 1 else None
            t = None if pair is None else pair[1]
            f = None if pair is None else pair[2] - event.carrier_hz
            use_pilot = self.replace_carrier and pair is not None
            attributes = dict(vars(event), available_s=release, hz=f if use_pilot else event.hz)
            packet = PilotIRA(**attributes, carrier_time_s=t if use_pilot else event.time_s,
                              has_pilot=pair is not None, decoder_hz=event.hz, pilot_hz=f, pilot_time_s=t,
                              rf_sigma_hz=20. if use_pilot else float(noise.sigmas()[int(pair is not None)]))
            noise.learn(packet)
            yield packet
