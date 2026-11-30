"""Strict archived EOP/leap inputs for UTC and Astropy TEME -> ITRS.

No downloads, fallback polar motion, inferred epochs, or UT1=UTC substitution.
Astropy/ERFA global table changes are scoped under a lock; avoid unrelated
concurrent Astropy operations outside this context in the same process.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from threading import RLock
import warnings

import erfa
import numpy as np
from astropy import units as u
from astropy.coordinates import TEME, ITRS, CartesianRepresentation, CartesianDifferential
from astropy.time import Time, TimeDelta
from astropy.utils import iers

from .._validation import vector
from ..sensor_measurements.common import evidence

_LOCK = RLock()


class EarthOrientationUnavailable(ValueError):
    pass


class LeapSecondPolicyError(ValueError):
    pass


@dataclass(frozen=True)
class UtcEpoch:
    """Explicit scalar ISO UTC ending Z; no naive datetime or numeric timestamp."""
    isot: str

    def __post_init__(self):
        if not isinstance(self.isot, str) or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z", self.isot):
            raise ValueError("UTC epoch must be explicit ISO YYYY-MM-DDTHH:MM:SS[.fraction]Z")


class ArchivedTimeFrames:
    def __init__(self, eop_path, leap_path, *, allow_predictive_eop, provenance):
        if not isinstance(allow_predictive_eop, bool):
            raise TypeError("explicit Boolean allow_predictive_eop required")
        self.provenance = evidence(provenance, "time archive provenance")
        self.eop_path, self.leap_path = Path(eop_path), Path(leap_path)
        self.eop_sha256 = sha256(self.eop_path.read_bytes()).hexdigest()
        self.leap_sha256 = sha256(self.leap_path.read_bytes()).hexdigest()
        self._table = iers.IERS_A.open(str(self.eop_path))
        self._leaps = iers.LeapSeconds.open(str(self.leap_path))
        self.allow_predictions = allow_predictive_eop
        if len(self._table) < 2 or len(self._leaps) < 1:
            raise EarthOrientationUnavailable("empty EOP/leap archive")

    @contextmanager
    def context(self):
        with _LOCK, iers.conf.set_temp("auto_download", False), \
                iers.conf.set_temp("iers_degraded_accuracy", "error"), \
                iers.earth_orientation_table.set(self._table):
            saved = erfa.leap_seconds.get().copy().view(np.recarray)
            saved.expires = erfa.leap_seconds.expires
            try:
                erfa.leap_seconds.set(self._leaps)
                yield
            finally:
                erfa.leap_seconds.set(saved)

    def parse(self, epoch):
        """Call inside context. All conversions are scoped to archived inputs."""
        if not isinstance(epoch, UtcEpoch):
            raise TypeError("explicit UtcEpoch required")
        with warnings.catch_warnings():
            warnings.simplefilter("error", erfa.ErfaWarning)
            try:
                time = Time(epoch.isot[:-1], format="isot", scale="utc", precision=9)
                # Force leap-table-dependent validation inside the archive scope.
                _ = time.tai
            except (ValueError, erfa.ErfaWarning) as exc:
                raise LeapSecondPolicyError(str(exc)) from exc
        if time.utc.mjd < float(self._leaps["mjd"][0]) or time.utc >= self._leaps.expires:
            raise LeapSecondPolicyError("UTC outside archived leap-second coverage/expiry")
        # ERFA normalizes invalid :60 labels with a warning; also enforce exact
        # canonical label for non-leap calendar/time components.
        if time.isot[:19] != epoch.isot[:19]:
            raise LeapSecondPolicyError("invalid or normalized UTC calendar/leap label")
        return time

    def diagnostics(self, time, *, derivative_padding_s=1.0):
        """Require UT1 and polar motion for t +/- frame finite-difference pad."""
        statuses = []
        for dt in (-derivative_padding_s, 0.0, derivative_padding_s):
            probe = time+TimeDelta(dt, format="sec")
            if probe.utc >= self._leaps.expires:
                raise LeapSecondPolicyError("frame derivative outside leap archive expiry")
            dut1, status_u = self._table.ut1_utc(probe, return_status=True)
            xp, yp, status_p = self._table.pm_xy(probe, return_status=True)
            statuses.extend((int(status_u), int(status_p)))
            if min(int(status_u), int(status_p)) < 0:
                raise EarthOrientationUnavailable("UTC outside archived UT1/polar-motion coverage")
            if not np.all(np.isfinite([dut1.to_value(u.s), xp.to_value(u.rad), yp.to_value(u.rad)])):
                raise EarthOrientationUnavailable("missing/nonfinite UT1 or polar motion")
        predictive = iers.FROM_IERS_A_PREDICTION in statuses
        if predictive and not self.allow_predictions:
            raise EarthOrientationUnavailable("predicted EOP requires explicit opt-in")
        dut1 = self._table.ut1_utc(time).to_value(u.s)
        xp, yp = self._table.pm_xy(time)
        return {"predictive_eop": bool(predictive), "ut1_minus_utc_s": float(dut1),
                "polar_motion_x_rad": float(xp.to_value(u.rad)), "polar_motion_y_rad": float(yp.to_value(u.rad)),
                "eop_sha256": self.eop_sha256, "leap_sha256": self.leap_sha256}

    def transform(self, position_teme_m, velocity_teme_mps, epoch):
        with self.context():
            time = self.parse(epoch)
            diagnostics = self.diagnostics(time)
            # Do not allow a cached time.delta_ut1_utc from an unrelated table.
            time.delta_ut1_utc = diagnostics["ut1_minus_utc_s"]
            representation = CartesianRepresentation(vector(position_teme_m, 3, "TEME position [m]")*u.m,
                         differentials=CartesianDifferential(vector(velocity_teme_mps, 3, "TEME velocity [m/s]")*u.m/u.s))
            # Supplying the differential makes Astropy include dR/dt*r. A mere
            # matrix rotation of velocity would miss hundreds of meters/second.
            fixed = TEME(representation, obstime=time).transform_to(ITRS(obstime=time))
            r = fixed.cartesian.xyz.to_value(u.m)
            v = fixed.cartesian.differentials["s"].d_xyz.to_value(u.m/u.s)
            if not np.all(np.isfinite(np.r_[r, v])):
                raise EarthOrientationUnavailable("nonfinite frame transformation")
            return r, v, diagnostics

    def transform_many(self, positions_teme_m, velocities_teme_mps, epoch):
        """Same validated differential transform, vectorized at ONE scalar epoch.

        No interpolation, UT1 approximation or cached policy decision. Positions
        and velocities are (N,3); Astropy broadcasts the common epoch/frame rate.
        """
        r,v=np.asarray(positions_teme_m,float),np.asarray(velocities_teme_mps,float)
        if r.ndim!=2 or r.shape[1]!=3 or len(r)==0 or v.shape!=r.shape or not np.all(np.isfinite(np.r_[r,v])):
            raise ValueError("finite matching nonempty N-by-3 TEME arrays required")
        with self.context():
            time=self.parse(epoch);diagnostics=self.diagnostics(time)
            time.delta_ut1_utc=diagnostics['ut1_minus_utc_s']
            representation=CartesianRepresentation(r.T*u.m,differentials=CartesianDifferential(v.T*u.m/u.s))
            fixed=TEME(representation,obstime=time).transform_to(ITRS(obstime=time))
            re=fixed.cartesian.xyz.to_value(u.m).T
            ve=fixed.cartesian.differentials['s'].d_xyz.to_value(u.m/u.s).T
            if not np.all(np.isfinite(np.r_[re,ve])):raise EarthOrientationUnavailable("nonfinite batched frame transform")
            return re,ve,diagnostics

    def check_sgp4_epochs_many(self, tle_epochs, requested_epoch):
        """Full scalar-epoch validation; share only calendar-DAY invariants.

        Leap insertion-day duration/TAI-UTC depend on date, not satellite. Every
        exact input label is still parsed and coverage-checked. All date checks
        are recomputed per call under the archived tables, not persisted blindly.
        """
        with self.context():
            end=self.parse(requested_epoch)
            starts=tuple(self.parse(epoch) for epoch in tle_epochs)
            calendar={}
            for time in (*starts,end):
                ymd=time.utc.ymdhms;date=time.utc.isot[:10]
                if float(ymd.second)>=60:raise LeapSecondPolicyError("SGP4 insertion-day propagation deliberately unsupported")
                if date not in calendar:
                    midnight=Time(date+'T00:00:00',scale='utc')
                    following=Time(float(np.floor(midnight.utc.mjd)+1),format='mjd',scale='utc')
                    duration=(following.tai-midnight.tai).to_value(u.s)
                    if abs(duration-86400)>.1:raise LeapSecondPolicyError("SGP4 insertion-day propagation deliberately unsupported")
                    calendar[date]=float(erfa.dat(int(ymd.year),int(ymd.month),int(ymd.day),0))
            if any(calendar[t.utc.isot[:10]]!=calendar[end.utc.isot[:10]] for t in starts):
                raise LeapSecondPolicyError("SGP4 request crosses a UTC leap transition relative to TLE epoch")
            return end,starts

    def elapsed_tai_seconds(self, start, end):
        """Continuous SI elapsed seconds; unlike POSIX this distinguishes :60."""
        with self.context():
            return float((self.parse(end).tai-self.parse(start).tai).to_value(u.s))

    def shift_utc(self, epoch, elapsed_s):
        """Explicit SI elapsed-time shift; never infer an observation's UTC origin."""
        if isinstance(elapsed_s, bool) or not np.isscalar(elapsed_s) or not np.isfinite(elapsed_s):
            raise ValueError("finite scalar elapsed seconds required")
        with self.context():
            with warnings.catch_warnings():
                warnings.simplefilter("error", erfa.ErfaWarning)
                try:
                    shifted = self.parse(epoch).tai+TimeDelta(float(elapsed_s), format="sec")
                    shifted.precision = 9
                    result = UtcEpoch(shifted.utc.isot+"Z")
                except (ValueError, erfa.ErfaWarning) as exc:
                    raise LeapSecondPolicyError(str(exc)) from exc
            self.parse(result)  # Recheck archived leap coverage after the shift.
            return result

    def check_sgp4_leap_policy(self, tle_epoch, requested_epoch):
        """SGP4 UTC-day convention is not a physical leap-second integrator.

        Fail explicitly on an insertion day or a TLE-to-request leap transition,
        instead of silently smoothing/relabeling leap seconds in Julian dates.
        TEME/ITRS transformation itself supports valid leap-second epochs.
        """
        with self.context():
            start, end = self.parse(tle_epoch), self.parse(requested_epoch)
            offsets = []
            for time in (start, end):
                ymd = time.utc.ymdhms
                offset = erfa.dat(int(ymd.year), int(ymd.month), int(ymd.day), 0.0)
                offsets.append(float(offset))
                midnight = Time(time.utc.isot[:10]+"T00:00:00", scale="utc")
                next_midnight = Time(float(np.floor(midnight.utc.mjd)+1), format="mjd", scale="utc")
                duration = (next_midnight.tai-midnight.tai).to_value(u.s)
                if abs(duration-86400) > 0.1 or float(ymd.second) >= 60:
                    raise LeapSecondPolicyError("SGP4 insertion-day propagation deliberately unsupported; no timestamp substitution")
            if offsets[0] != offsets[1]:
                raise LeapSecondPolicyError("SGP4 request crosses a UTC leap transition relative to TLE epoch")


@dataclass(frozen=True)
class FilterEpochMapping:
    origin_utc: UtcEpoch
    origin_filter_s: float

    def __post_init__(self):
        if not isinstance(self.origin_utc, UtcEpoch) or not np.isfinite(self.origin_filter_s):
            raise ValueError("explicit UTC origin and finite filter time required")

    def seconds(self, epoch, archive):
        return float(self.origin_filter_s)+archive.elapsed_tai_seconds(self.origin_utc, epoch)
