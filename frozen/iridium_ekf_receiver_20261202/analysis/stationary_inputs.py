"""Causal decoded-IRA and labelled-paging replay for the stationary challenge.

An Event carries the sampled RF epoch AND the time the packet can be consumed.
Orbit states use the archived coarse date plus a caller-supplied clock-corrected
relative time. Only the capture harness needs to know the end of a recording.
"""

import csv
import heapq
import json
import math
from array import array
from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sgp4 import omm
from sgp4.api import Satrec

from clock_solution.clock import A, C, E2, ERA, H, PERIOD, wrap


@dataclass(frozen=True)
class Event:
    kind: str
    time_s: float
    available_s: float
    sat: int = 0
    hz: float = 0.0
    carrier_hz: float = 0.0
    xyz_m: tuple | None = None
    phase_s: float | None = None
    timing: bool = True
    full_slot: bool = False


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


class OrbitCatalog:
    """Position and its first two time derivatives in rotating ECEF."""

    def __init__(self, tle, sample_zero_ns):
        days, nanos = divmod(sample_zero_ns, 86_400_000_000_000)
        self.jd = 2440587.5 + days
        self.day_seconds = nanos / 1e9
        self.satellites = {}
        for row in _rows(tle):
            # Operating-slot mean motion cutoff used in clock_solution/clock.py.
            if abs(float(row["MEAN_MOTION"]) - 1440 / 100.4) >= 0.04:
                continue
            rec = Satrec()
            omm.initialize(rec, row)
            self.satellites[int(row["NORAD_CAT_ID"])] = rec

    def _position(self, rec, t):
        frac = (self.day_seconds + t) / 86400.0
        status, pos, _ = rec.sgp4(self.jd, frac)
        if status:
            raise ValueError(f"SGP4 error {status} for NORAD {rec.satnum}")
        centuries = ((self.jd - 2451545.0) + frac) / 36525.0
        gmst = (67310.54841 + (876600.0 * 3600 + 8640184.812866) * centuries
                + 0.093104 * centuries**2 - 6.2e-6 * centuries**3)
        angle = gmst * (2 * math.pi / 86400)
        co, si = math.cos(angle), math.sin(angle)
        x, y, z = pos
        return np.array((co*x + si*y, -si*x + co*y, z)) * 1000

    def state(self, sat, corrected_relative_time_s):
        """Three SGP4 calls with fixed half-second numerical differences.

        Differentiating transformed positions follows the same convention as
        clock.Orbit's position spline. Orbit evaluations need no received data.
        """
        rec = self.satellites[sat]
        t = corrected_relative_time_s
        before = self._position(rec, t-0.5)
        position = self._position(rec, t)
        after = self._position(rec, t+0.5)
        return position, after-before, (after-2*position+before)/0.25


class PagingClock:
    """Bounded median of complete acquisition-group headers, as in clock.paging."""

    def __init__(self, catalog):
        # The orbital elements are known at startup. Use catalog perigees and
        # apogees in place of clock.paging's radii at all future reception epochs.
        orbits = catalog.satellites.values()
        low_radius = min(r.altp*r.radiusearthkm + r.radiusearthkm for r in orbits)*1000
        high_radius = max(r.alta*r.radiusearthkm + r.radiusearthkm for r in orbits)*1000
        tau_lo = (low_radius - (A+H))/C
        tau_hi = math.sqrt(high_radius**2 - (A*math.sqrt(1-E2)+H)**2)/C
        self.delay_midpoint_s = (tau_lo + tau_hi + 0.02032)/2
        # One acquisition group's worth of frames (48). A bounded median
        # still rejects isolated wrong paging labels after a long RF outage.
        self.history = deque(maxlen=48)
        self.bias_s = None

    def observe(self, phase_s):
        self.history.append(float(phase_s))
        phases = np.asarray(self.history)
        center = np.angle(np.mean(np.exp((2j*np.pi/PERIOD)*phases)))*PERIOD/(2*np.pi)
        median = center + np.median(wrap(phases-center, PERIOD))
        self.bias_s = float(wrap(median, PERIOD) - self.delay_midpoint_s)
        return self.bias_s


class RunInputs:
    """Align archived decoder outputs into an availability-ordered event stream."""

    def __init__(self, root, day=None, start_s=0.0, exclude=None, *, orbit_file=None):
        root = Path(root)
        if orbit_file is None:
            day = str(day)
            tle_name = {"1125": "tle11_26_26", "1129": "tle11_29_26", "1130": "tle11_30_26.csv"}[day]
            tle = root / "tle" / tle_name
            self.folder = next((root / "runs").glob(f"*2026{day}_*"))
        else:
            if day is not None:
                raise ValueError("Specify a recording directory and OMM file, or an archived day")
            tle = Path(orbit_file)
            self.folder = root
        anchor = json.loads((self.folder / "capture.utc_model.json").read_text(encoding="utf-8-sig"))
        damaged_archive = day == "1129" or anchor.get("capture_id") == "windows_live_20261129_212524_19f522"
        self.start_s = max(float(start_s), 260.6 if damaged_archive else 0.0)
        sample_zero_ns = int(anchor["sample_zero_utc_estimate_ns"])
        self.zero_utc = sample_zero_ns / 1e9
        self.rate = float(anchor["nominal_sample_rate_sps"])
        self.samples = int(anchor["recorded_samples"])
        if not math.isfinite(self.rate) or self.rate <= 0 or self.samples <= 0:
            raise ValueError("Capture duration and nominal sample rate must be positive and finite")
        self.end_s = self.samples / self.rate
        self.block_ends = None
        self.complete_block_index = orbit_file is not None
        # All three recordings use a fixed callback block, except the final
        # partial block. The last sample cannot be used before its block ends.
        if orbit_file is None:
            self.block_size = int(next(_rows(self.folder / "capture.blocks.csv"))["num_samples"])
        else:
            if anchor.get("discontinuities"):
                raise ValueError("Export each continuous sample-clock segment as a separate recording")
            self._index_blocks()
        self.orbits = OrbitCatalog(tle, sample_zero_ns)
        if not self.orbits.satellites:
            raise ValueError("The OMM CSV contains no operating Iridium satellites")
        if exclude is None:
            self.exclude = set()
        elif isinstance(exclude, (str, int, np.integer)):
            self.exclude = {int(exclude)}
        else:
            self.exclude = set(map(int, exclude))
        # Both NORADs occupy the same slot, including in deletion tests.
        if self.exclude & {41921, 43570}:
            self.exclude.update((41921, 43570))

    def new_clock(self):
        return PagingClock(self.orbits)

    def _index_blocks(self):
        """Index capture framing only. No RF measurements or decoder results enter."""
        ends = array("Q")
        offset = 0
        standard = True
        for row in _rows(self.folder / "capture.blocks.csv"):
            length = int(row["num_samples"])
            if int(row["first_sample_index"]) != offset or length <= 0:
                raise ValueError("Capture block indices must be contiguous from sample zero")
            if not ends:
                self.block_size = length
            offset += length
            ends.append(offset)
            if length != self.block_size and (offset != self.samples or length > self.block_size):
                standard = False
        if offset != self.samples:
            raise ValueError("Block index length differs from recorded_samples")
        if not standard:
            self.block_ends = ends

    def _block_end(self, stop_sample):
        # burst_stop_sample is an exclusive stop in the decoded frame table.
        stop_sample = int(stop_sample)
        if self.complete_block_index and not 0 < stop_sample <= self.samples:
            raise ValueError(f"Frame stop outside capture: {stop_sample}")
        if self.block_ends is not None:
            return self.block_ends[bisect_left(self.block_ends, stop_sample)] / self.rate
        blocks = (stop_sample + self.block_size - 1) // self.block_size
        return min(self.samples, blocks*self.block_size)/self.rate

    def _ira(self):
        packets = _rows(self.folder / "decoded_ira_review.csv")
        seeds = _rows(self.folder / "ira_seed_events.csv")
        identities = {}
        co_slot = None
        for row, seed in zip(packets, seeds, strict=True):
            if row["demod_id"] != seed["demod_id"]:
                raise ValueError("IRA packet and availability tables are misaligned")
            time_s = float(row["time_s"])
            if (time_s < self.start_s or row["header_id_usable"] != "1"
                    or row["timestamp_basis"] != "CORRELATED_UNIQUE_WORD"
                    or row["recording_end_truncated"] == "1"):
                continue
            available = max(float(seed["available_s"]), self._block_end(row["burst_stop_sample"]))
            radio = int(row["satellite_id"])
            # This field is a same-packet TLE comparison of the broadcast
            # spacecraft coordinates, independent of any site or saved fix.
            match = seed["position_match_status"] == "eligible_position_match"
            if match:
                match_id = int(seed["nearest_norad_id"])
                previous = identities.setdefault(radio, match_id)
                if previous != match_id and radio != 88:
                    continue
            sat = 42961 if radio == 88 else identities.get(radio)
            if sat not in self.orbits.satellites or sat in self.exclude:
                continue
            if sat in (41921, 43570):
                if co_slot is None:
                    co_slot = sat
                elif sat != co_slot:
                    continue
            hz = float(row["nominal_channel7_offset_hz"])
            carrier = float(row["frequency_hz"]) - hz
            xyz = None
            if (match and int(seed["nearest_norad_id"]) == sat
                    and row["position_type"] == "spacecraft_position"
                    and row["bch_complete"] == "1" and row["parity_failed_blocks"] == "0"):
                xyz = tuple(1000*float(row[f"ecef_{axis}_km"]) for axis in "xyz")
            # 24 UW bits + 32 transmitted bits per 21 decoded BCH information
            # bits + 64 bits per recognized fill pair. Count validated blocks,
            # not trailing demodulator bits. See message_decoder.hpp::decodeIra.
            verified_bits = (24 + 32*(len(row["decoded_data_bits"])//21)
                             + 64*int(row["fill_pairs"]))
            full = (row["bch_complete"] == "1" and row["parity_failed_blocks"] == "0"
                    and verified_bits == 888)
            yield Event("ira", time_s, available, sat, hz, carrier, xyz, full_slot=full)

    def _paging_packets(self):
        decoded = _rows(self.folder / "decoded_ims_review.csv")
        frames = (r for r in _rows(self.folder / "all_demodulated_frames.csv")
                  if r["packet_result"] in ("IMS_BCH_COMPLETE", "IMS_PARTIAL_BCH"))
        for row, frame in zip(decoded, frames, strict=True):
            if row["demod_id"] != frame["demod_id"]:
                raise ValueError("IMS header and frame sample tables are misaligned")
            time_s = float(row["time_s"])
            block, slot = int(row["superframe_block"]), int(row["frame"])
            if (time_s < self.start_s or row["group"] != "A" or row["bch_complete"] != "1"
                    or not 1 <= block <= 9 or not 1 <= slot <= 48
                    or frame["recording_end_truncated"] == "1"):
                continue
            label = 240*(block-1) + slot-1
            phase = wrap(wrap(self.zero_utc - ERA, PERIOD) + time_s - 0.09*label, PERIOD)
            event = Event("paging", time_s, self._block_end(frame["burst_stop_sample"]), phase_s=phase)
            yield event, row, frame

    def _paging(self):
        for event, _, _ in self._paging_packets():
            yield event

    def events(self):
        last = -math.inf
        for event in heapq.merge(self._ira(), self._paging(), key=lambda e: e.available_s):
            if event.available_s < max(event.time_s, last):
                raise ValueError("Frame availability precedes its RF epoch or a previous event")
            last = event.available_s
            yield event
