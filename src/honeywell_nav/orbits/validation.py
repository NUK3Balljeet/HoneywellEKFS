"""Offline candidate diagnostics, SI range-rate sensitivities and TLE disagreement.

No RF measurement construction, fitted carrier, internal-ID association or EKF.
Every historical epoch is caller-labelled as a hypothesis, never inferred here.
"""

from dataclasses import dataclass
import numpy as np

from .._validation import vector
from ..sensor_measurements.common import evidence, finite
from .tle import select_tle
from .propagation import StaleTleError
from .time_frames import UtcEpoch
from .visibility import elevation


@dataclass(frozen=True)
class CandidateHypothesis:
    label: str
    norad_id: int
    epoch_utc: UtcEpoch
    provenance: str
    # Intentionally no internal Iridium ID: choosing a NORAD candidate is not a
    # decoded-ID mapping or confirmation of which RF emitter was received.

    def __post_init__(self):
        evidence(self.label, "hypothesis label")
        evidence(self.provenance, "hypothesis provenance")
        if isinstance(self.norad_id, bool) or not isinstance(self.norad_id, int) or self.norad_id < 1:
            raise ValueError("candidate NORAD ID must be positive integer")
        if not isinstance(self.epoch_utc, UtcEpoch):
            raise TypeError("explicit hypothetical UTC epoch required")


def assess_candidate(records, hypothesis, propagator):
    """Report missing/future/stale elements without propagating a substitute.

    Structural and EOP errors still raise; they are not mistaken for absent TLEs.
    A successful result is explicitly only a candidate orbital prediction.
    """
    if not isinstance(hypothesis, CandidateHypothesis):
        raise TypeError("CandidateHypothesis required")
    records = tuple(records)
    choices = [r for r in records if r.norad_id == hypothesis.norad_id]
    result = {"label": hypothesis.label, "norad_id": hypothesis.norad_id,
              "hypothetical_utc": hypothesis.epoch_utc.isot,
              "provenance": hypothesis.provenance, "RF_association_confirmed": False,
              "available_elements": [dict(epoch_utc=r.epoch_utc.isot, tle_sha256=r.sha256,
                  source=r.source, signed_age_days=propagator.frames.elapsed_tai_seconds(
                      r.epoch_utc, hypothesis.epoch_utc)/86400) for r in choices]}
    if not choices:
        result.update(status="blocked_missing_catalog_elements", prediction=None)
        return result
    if not propagator.allow_future_tle and all(e['signed_age_days'] < 0 for e in result['available_elements']):
        result.update(status="blocked_only_future_elements", prediction=None)
        return result
    record = select_tle(records, hypothesis.norad_id, hypothesis.epoch_utc, propagator.frames,
                        allow_future_tle=propagator.allow_future_tle)
    try:
        prediction = propagator.propagate(record, hypothesis.epoch_utc)
    except StaleTleError as exc:
        result.update(status="blocked_tle_age_policy", reason=str(exc), prediction=None)
        return result
    result.update(status="candidate_orbit_only", prediction=prediction)
    return result


def range_rate_timing_sensitivity(propagator, record, epoch, receiver_e_m, *, step_s):
    """Stationary ECEF antenna; derivative of geometric range rate [m/s²].

    This is geometry sensitivity, NOT orbit truth/error or a frequency covariance.
    No RF carrier is needed or inferred. For moving receivers an independently
    specified trajectory would be required; this function does not freeze a UAV.
    """
    dt = finite(step_s, "finite difference step [s]", positive=True)
    receiver = vector(receiver_e_m, 3, "stationary receiver ECEF [m]")
    outputs = []
    for shift in (-dt, 0, dt):
        prediction = propagator.propagate(record, propagator.frames.shift_utc(epoch, shift))
        outputs.append((prediction, elevation(prediction, receiver, minimum_elevation_rad=0)))
    minus, center, plus = outputs
    position_fd = (plus[0].position_e_m-minus[0].position_e_m)/(2*dt)
    c = 299792458.0  # Exact SI speed of light; not a satellite carrier assumption.
    rr = center[1].range_rate_mps
    rr_dot = (plus[1].range_rate_mps-minus[1].range_rate_mps)/(2*dt)
    return {"epoch_utc": epoch.isot, "norad_id": record.norad_id,
            "stationary_receiver_e_m": receiver.tolist(), "step_s":dt,
            "range_m":center[1].range_m, "range_rate_mps":rr,
            "elevation_rad":center[1].elevation_rad,
            "range_rate_time_derivative_mps2":float(rr_dot),
            "geometric_fractional_frequency_shift":-rr/c,
            "geometric_fractional_shift_time_derivative_per_s":float(-rr_dot/c),
            "ecef_velocity_fd_max_component_discrepancy_mps":float(np.max(np.abs(position_fd-center[0].velocity_e_mps))),
            "meaning":"local stationary-receiver geometry sensitivity; no RF identity, carrier or covariance"}


def compare_element_sets(propagator, first, second, epoch, receiver_e_m):
    """Two same-catalog TLE predictions at ONE epoch; no accuracy bound implied."""
    if first.norad_id != second.norad_id:
        raise ValueError("TLE disagreement requires the same NORAD ID")
    if first.sha256 == second.sha256:
        raise ValueError("distinct element sets required; identical copies cannot measure disagreement")
    a, b = (propagator.propagate(record, epoch) for record in (first, second))
    va, vb = (elevation(prediction, receiver_e_m, minimum_elevation_rad=0) for prediction in (a,b))
    return {"norad_id":first.norad_id, "common_epoch_utc":epoch.isot,
            "first_tle_epoch_utc":first.epoch_utc.isot,"second_tle_epoch_utc":second.epoch_utc.isot,
            "first_signed_age_days":a.tle_age_days,"second_signed_age_days":b.tle_age_days,
            "first_tle_sha256":first.sha256,"second_tle_sha256":second.sha256,
            "first_source":first.source,"second_source":second.source,
            "position_disagreement_m":float(np.linalg.norm(a.position_e_m-b.position_e_m)),
            "velocity_disagreement_mps":float(np.linalg.norm(a.velocity_e_mps-b.velocity_e_mps)),
            "range_rate_disagreement_mps":vb.range_rate_mps-va.range_rate_mps,
            "meaning":"TLE-to-TLE consistency only; no independent orbit truth or statistical error bound"}
