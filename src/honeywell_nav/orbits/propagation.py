"""SGP4 WGS72 -> TEME -> explicitly archived-EOP ITRS; exact-epoch LRU only."""

from collections import OrderedDict
from dataclasses import dataclass
from threading import RLock

import numpy as np
from astropy import units as u
from sgp4.api import SGP4_ERRORS

from ..doppler import SatelliteState
from ..sensor_measurements.common import evidence, finite
from .tle import TleRecord
from .time_frames import UtcEpoch


class StaleTleError(ValueError):
    pass


class Sgp4PropagationError(ValueError):
    pass


@dataclass(frozen=True)
class OrbitalPrediction:
    name: str
    norad_id: int
    epoch_utc: UtcEpoch
    tle_epoch_utc: UtcEpoch
    tle_age_days: float
    position_teme_m: object
    velocity_teme_mps: object
    position_e_m: object
    velocity_e_mps: object
    tle_sha256: str
    eop_diagnostics: dict
    accuracy_status: str = "TLE orbit uncertainty NOT quantified; not perfectly accurate"
    tle_source: str | None = None

    def __post_init__(self):
        from types import MappingProxyType
        for name in ("position_teme_m", "velocity_teme_mps", "position_e_m", "velocity_e_mps"):
            a = np.array(getattr(self, name), dtype=float, copy=True)
            if a.shape != (3,) or not np.all(np.isfinite(a)):
                raise ValueError("invalid propagated state")
            a.setflags(write=False)
            object.__setattr__(self, name, a)
        object.__setattr__(self, "eop_diagnostics", MappingProxyType(dict(self.eop_diagnostics)))


@dataclass(frozen=True)
class CarrierAssignment:
    """Externally supplied carrier info; never inferred from TLE/constellation."""
    norad_id: int
    constellation: str
    carrier_hz: float
    transmitter_offset: float
    transmitter_key: str
    provenance: str
    synthetic: bool

    def __post_init__(self):
        if isinstance(self.norad_id, bool) or not isinstance(self.norad_id, int) or self.norad_id < 1:
            raise ValueError("positive NORAD ID required")
        for name in ("constellation", "transmitter_key", "provenance"):
            evidence(getattr(self, name), name)
        object.__setattr__(self, "carrier_hz", finite(self.carrier_hz, "carrier [Hz]", positive=True))
        object.__setattr__(self, "transmitter_offset", finite(self.transmitter_offset, "transmitter fractional offset"))
        if not isinstance(self.synthetic, bool):
            raise TypeError("explicit synthetic carrier declaration required")


class OrbitPropagator:
    def __init__(self, time_frames, *, maximum_tle_age_days, allow_future_tle=False, cache_size=256):
        self.frames = time_frames
        self.max_age_days = finite(maximum_tle_age_days, "TLE age limit [days]", positive=True)
        if not isinstance(allow_future_tle, bool) or isinstance(cache_size, bool) or not isinstance(cache_size, int) or cache_size < 0:
            raise ValueError("explicit future-TLE Boolean and nonnegative cache size required")
        self.allow_future_tle, self.cache_size = allow_future_tle, cache_size
        self._cache, self._satellites = OrderedDict(), {}
        self._lock, self.cache_hits, self.cache_misses = RLock(), 0, 0

    def _validated_time(self, record, epoch):
        if not isinstance(record, TleRecord):
            raise TypeError("validated TleRecord required")
        self.frames.check_sgp4_leap_policy(record.epoch_utc, epoch)
        time = self.frames.parse(epoch)
        tle_time = self.frames.parse(record.epoch_utc)
        age = float((time.tai-tle_time.tai).to_value(u.day))
        if age < -1e-10 and not self.allow_future_tle:
            raise StaleTleError("requested epoch precedes TLE; explicit future-TLE opt-in required")
        if abs(age) > self.max_age_days:
            raise StaleTleError(f"TLE age {age:.6f} days exceeds configured {self.max_age_days:g} days")
        return time, age

    def _teme(self, record, time):
        # setdefault(record.sha256, record.satrec()) eagerly reconstructed a
        # Satrec even on hits. Preserve initialization across requested epochs.
        if record.sha256 not in self._satellites:
            self._satellites[record.sha256] = record.satrec()
        satellite = self._satellites[record.sha256]
        error, position, velocity = satellite.sgp4(float(time.utc.jd1), float(time.utc.jd2))
        if error:
            raise Sgp4PropagationError(f"NORAD {record.norad_id}: SGP4 {error}: {SGP4_ERRORS.get(error, 'unknown status')}")
        r, v = np.asarray(position)*1000.0, np.asarray(velocity)*1000.0
        if not np.all(np.isfinite(np.r_[r, v])):
            raise Sgp4PropagationError("SGP4 returned nonfinite TEME state")
        return r, v

    def teme(self, record, epoch):
        """SI TEME result; EOP not needed, but explicit UTC/leap/age policy is."""
        with self._lock, self.frames.context():
            time, _ = self._validated_time(record, epoch)
            r, v = self._teme(record, time)
            return r.copy(), v.copy()

    def propagate(self, record, epoch):
        with self._lock, self.frames.context():
            time, age = self._validated_time(record, epoch)
            # Validate availability/policy even on cache hits.
            self.frames.diagnostics(time)
            key = (record.sha256, record.name, record.source, epoch.isot,
                   self.frames.eop_sha256, self.frames.leap_sha256)
            if key in self._cache:
                self.cache_hits += 1
                self._cache.move_to_end(key)
                return self._cache[key]
            self.cache_misses += 1
            r_teme, v_teme = self._teme(record, time)
            r_e, v_e, diagnostics = self.frames.transform(r_teme, v_teme, epoch)
            result = OrbitalPrediction(record.name, record.norad_id, epoch, record.epoch_utc, age,
                                        r_teme, v_teme, r_e, v_e, record.sha256, diagnostics,
                                        tle_source=record.source)
            if self.cache_size:
                self._cache[key] = result
                if len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
            return result

    def propagate_many(self, records, epoch):
        records = tuple(records)
        if len({r.norad_id for r in records}) != len(records):
            raise ValueError("select exactly one TLE per NORAD ID before simultaneous propagation")
        return tuple(self.propagate(record, epoch) for record in records)

    def propagate_many_shared(self, records, epoch):
        """Opt-in shared-epoch path; original scalar/batch APIs are unchanged.

        Validate every TLE age/UTC label, all involved leap dates, request EOP
        and derivative coverage EVEN on cache hits. Transform misses as one
        CartesianDifferential array; never rotate velocity without frame rate.
        """
        records=tuple(records)
        if not records or any(not isinstance(r,TleRecord) for r in records):raise ValueError("nonempty validated TLE records required")
        if len({r.norad_id for r in records})!=len(records):raise ValueError("one TLE per NORAD ID required")
        with self._lock,self.frames.context():
            time,starts=self.frames.check_sgp4_epochs_many([r.epoch_utc for r in records],epoch)
            ages=[float((time.tai-t.tai).to_value(u.day)) for t in starts]
            for age in ages:
                if age < -1e-10 and not self.allow_future_tle:raise StaleTleError("requested epoch precedes TLE")
                if abs(age)>self.max_age_days:raise StaleTleError("TLE age exceeds configured limit")
            self.frames.diagnostics(time)
            keys=[(r.sha256,r.name,r.source,epoch.isot,self.frames.eop_sha256,self.frames.leap_sha256) for r in records]
            outputs=[None]*len(records);missing=[]
            for i,key in enumerate(keys):
                if key in self._cache:
                    self.cache_hits+=1;self._cache.move_to_end(key);outputs[i]=self._cache[key]
                else:self.cache_misses+=1;missing.append(i)
            if missing:
                teme=[self._teme(records[i],time) for i in missing]
                re,ve,diagnostics=self.frames.transform_many([x[0] for x in teme],[x[1] for x in teme],epoch)
                for j,i in enumerate(missing):
                    r=records[i]
                    value=OrbitalPrediction(r.name,r.norad_id,epoch,r.epoch_utc,ages[i],teme[j][0],teme[j][1],
                        re[j],ve[j],r.sha256,diagnostics,tle_source=r.source)
                    outputs[i]=value
                    if self.cache_size:
                        self._cache[keys[i]]=value
                        if len(self._cache)>self.cache_size:self._cache.popitem(last=False)
            return tuple(outputs)

    def to_satellite_state(self, prediction, assignment, mapping, *, orbit_uncertainty_policy):
        """Connect to Stage 5 without claiming RF identification or perfect orbits.

        Policy is mandatory: describe a conditional synthetic test or externally
        modeled correlated orbit uncertainty. No arbitrary orbital sigma is used.
        """
        evidence(orbit_uncertainty_policy, "orbit uncertainty handling")
        if prediction.norad_id != assignment.norad_id:
            raise ValueError("carrier assignment/NORAD ID mismatch")
        timestamp = mapping.seconds(prediction.epoch_utc, self.frames)
        provenance = (f"propagated candidate NORAD {prediction.norad_id}; RF association NOT confirmed; "
                      f"UTC={prediction.epoch_utc.isot}; TLE={prediction.tle_sha256}; "
                      f"TLE source={prediction.tle_source}; "
                      f"EOP={self.frames.eop_sha256}; leap={self.frames.leap_sha256}; "
                      f"TLE age={prediction.tle_age_days:.9g}d; {prediction.accuracy_status}; "
                      f"uncertainty handling={orbit_uncertainty_policy}; carrier={assignment.provenance}; "
                      f"synthetic carrier={assignment.synthetic}")
        return SatelliteState(str(prediction.norad_id), assignment.constellation, prediction.position_e_m,
                              prediction.velocity_e_mps, assignment.carrier_hz, assignment.transmitter_offset,
                              assignment.transmitter_key, timestamp, provenance)
