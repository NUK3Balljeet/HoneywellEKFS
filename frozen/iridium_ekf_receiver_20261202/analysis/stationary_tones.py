"""Associate Channel 3 pilot/unique-word observations with earlier decoded IRAs.

Uses the raw pilot frequency and availability in channel3_measurements.csv.
The archived satellite association, EKF status, ephemerides, receiver location,
and calibration fields do not participate in this decoder.
"""
import heapq
from collections import deque
from dataclasses import dataclass, replace
from statistics import median

try:
    from .stationary_inputs import Event, RunInputs, _rows
except ImportError:  # command-line entry points in analysis/
    from stationary_inputs import Event, RunInputs, _rows


# Simplex band starts at 1626 MHz, spacing 1/24 MHz, centers half a spacing
# into each channel. ICAO draft Iridium technical manual, simplex channel table.
SPACING_HZ = 1e6/24
CHANNEL3 = 1626e6 + 2.5*SPACING_HZ
CHANNEL7 = 1626e6 + 6.5*SPACING_HZ
FRAME = 0.09
# clock_solution.clock.cross_ranges uses this maximum IRA interpolation gap.
MAX_GAP = 21.6


@dataclass(frozen=True)
class ToneEvent(Event):
    carrier_time_s: float = 0.0
    candidate_id: str = ""
    frame_id: str = ""


class Track:
    def __init__(self):
        self.points = deque(maxlen=8)

    def observe(self, event):
        t = event.time_s
        hz = event.hz * CHANNEL7/event.carrier_hz
        if self.points and t <= self.points[-1][0]:
            return
        if self.points and t-self.points[-1][0] > MAX_GAP:
            self.points.clear()
        self.points.append((t, hz))

    def matches(self, event):
        prev_t, prev_f = self.points[-1]
        dt = event.time_s - prev_t
        if dt <= 0 or dt > MAX_GAP:
            return False
        hz = event.hz * CHANNEL7/event.carrier_hz
        # Common frame-phase test: a true path's changing travel time is
        # minus the integral of normalized Doppler. Compare only the modulo
        # 90 ms residual; an integral cycle is immaterial. No TLE enters.
        phase = dt - FRAME*round(dt/FRAME) + 0.5*(prev_f+hz)*dt/CHANNEL7
        # Design gates, fixed across dates: 10 us covers decoder marker scatter,
        # plus accumulated 500 Hz cross-channel/oscillator mismatch (challenge).
        if abs(phase) > 10e-6 + dt*500/CHANNEL7:
            return False
        # 500 Hz/s bounds the expected order of the range acceleration at
        # closest approach, with margin. Slopes from distinct prior frames
        # improve discrimination once a track has history. Gates are engineering
        # settings, not independently calibrated physical error bounds.
        if abs(hz-prev_f) > 100 + 500*dt:
            return False
        slopes = [(prev_f-f)/(prev_t-t) for t, f in self.points if prev_t-t >= 0.5]
        if slopes:
            prediction = prev_f + dt*median(slopes)
            return abs(hz-prediction) <= 100 + 25*dt + 2*dt**2
        return True


class Owners:
    def __init__(self):
        self.tracks = {}

    def observe(self, event):
        self.tracks.setdefault(event.sat, Track()).observe(event)

    def identify(self, event):
        owners = [sat for sat, track in self.tracks.items() if track.matches(event)]
        return owners[0] if len(owners) == 1 else None


class AugmentedInputs(RunInputs):
    channel3 = True

    def __init__(self, root, day=None, start_s=0.0, exclude=None, *, orbit_file=None):
        super().__init__(root, day, start_s, exclude, orbit_file=orbit_file)
        # Build ownership even for masked satellites so their tones do not
        # migrate to another satellite when preparing a deletion test.
        self.masked_satellites = self.exclude
        self.exclude = set()

    def _frames(self):
        # The original frames are in nondecreasing burst-stop order, including
        # where their UW markers overlap. Only already-complete blocks are read
        # by the join below. Access-code success identifies a downlink UW, not a
        # satellite or slot number on this channel.
        for row in _rows(self.folder / "all_demodulated_frames.csv"):
            if (row["direction"] == "DL" and row["access_code_ok"] == "1"
                    and row["packet_result"] == "UNSUPPORTED_TYPE_OR_IRA_DECODE_FAILED"
                    and row["recording_end_truncated"] != "1"):
                t = float(row["time_s"])
                f = float(row["frequency_hz"])
                if t >= self.start_s and abs(f-CHANNEL3) <= 45000:
                    yield self._block_end(row["burst_stop_sample"]), t, f, row["demod_id"]

    def _candidates(self):
        frames = self._frames()
        next_frame = next(frames, None)
        recent = deque()
        last_ready = self.start_s
        for row in _rows(self.folder / "channel3_measurements.csv"):
            if row["quality_flag"] != "PASS_TONE_COHERENCE":
                continue
            t = float(row["time_s"])
            f = float(row["rf_frequency_hz"])
            if t < self.start_s or abs(f-CHANNEL3) > 45000:
                continue
            # Both records must exist. Wait one frame period from the pilot to
            # disambiguate overlapping downlinks (no future-completing block
            # enters this decision). The pilot estimator supplies its own
            # measured decoder-completion timestamp.
            ready = max(float(row["available_s"]), t+FRAME, last_ready)
            if ready > self.end_s:
                break
            last_ready = ready
            while next_frame is not None and next_frame[0] <= ready:
                recent.append(next_frame)
                next_frame = next(frames, None)
            while recent and recent[0][0] < ready-4.32:
                recent.popleft()
            # UW follows the measured centroid inside the 2.56 ms pilot.
            # Window and RF tolerances were validated independently on decoded
            # Channel 7 IRAs. They apply identically on all three recordings.
            result = [q for q in recent if 0.0008 <= q[1]-t <= 0.00185
                      and abs(q[2]-f) < 100]
            if len(result) == 1:
                _, uw, _, frame_id = result[0]
                yield ToneEvent("tone", uw, ready, hz=f-CHANNEL3, carrier_hz=CHANNEL3,
                                carrier_time_s=t, candidate_id=row["candidate_id"], frame_id=frame_id)

    def unidentified(self):
        """Available raw inputs; assessment may withhold labelled IRA identities."""
        return heapq.merge(super().events(), self._candidates(), key=lambda e: e.available_s)

    def _owned(self):
        owners = Owners()
        last_tone = {}
        for event in self.unidentified():
            if event.kind == "paging":
                yield event
                continue
            if event.kind == "tone":
                owner = owners.identify(event)
                if owner is None:
                    continue
                # One physical UW per satellite/frame and accepted pilot.
                if event.time_s-last_tone.get(owner, -float("inf")) < FRAME/2:
                    continue
                last_tone[owner] = event.time_s
                event = replace(event, sat=owner)
            owners.observe(event)
            yield event

    def events(self):
        for event in self._owned():
            if event.sat not in self.masked_satellites:
                yield event
