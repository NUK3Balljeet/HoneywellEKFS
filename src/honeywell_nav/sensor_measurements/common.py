"""Acquisition metadata and validation shared by sensor adapters."""

from dataclasses import dataclass
import json

import numpy as np


def finite(value, name, *, positive=False, nonnegative=False):
    x = float(value)
    if not np.isfinite(x) or (positive and x <= 0) or (nonnegative and x < 0):
        raise ValueError(f"invalid {name}")
    return x


def evidence(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} requires an explicit provenance/verification description")
    return value


@dataclass(frozen=True)
class Acquisition:
    """ID is a sensor CONVERSION, not a serial row, receipt or plotting tick.

    fresh must come from a validated conversion-ready/counter protocol. This
    software cannot prove physical freshness without that hardware evidence.
    source/epoch/conversion_id jointly identify a globally unique acquisition.
    """

    source: str
    epoch: str
    conversion_id: str
    timestamp_s: float
    fresh: bool
    valid: bool = True
    reason: str = ""

    def __post_init__(self):
        for key in ("source", "epoch", "conversion_id"):
            evidence(getattr(self, key), key)
        object.__setattr__(self, "timestamp_s", finite(self.timestamp_s, "timestamp_s"))
        if not isinstance(self.fresh, bool) or not isinstance(self.valid, bool):
            raise TypeError("fresh and valid must be bool")
        if not self.valid:
            evidence(self.reason, "invalid acquisition reason")

    @property
    def observation_id(self):
        return json.dumps([self.source, self.epoch, self.conversion_id], separators=(",", ":"))

    @property
    def invalid_reason(self):
        if not self.valid:
            return self.reason
        return "not_a_fresh_conversion" if not self.fresh else None
