"""Strict, loss-preserving archived 2LE/3LE loader, NORAD identity and epoch."""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import calendar
import re

from sgp4.api import Satrec, WGS72
from sgp4.alpha5 import from_alpha5
from sgp4.io import twoline2rv
from sgp4.earth_gravity import wgs72

from .time_frames import UtcEpoch


def checksum(line):
    return (sum(int(c) for c in line[:68] if c.isdigit())+line[:68].count("-")) % 10


@dataclass(frozen=True)
class TleRecord:
    name: str
    norad_id: int
    epoch_utc: UtcEpoch
    line1: str
    line2: str
    source: str
    sha256: str

    @classmethod
    def parse(cls, name, line1, line2, *, source, expected_norad_id=None):
        if not isinstance(name, str) or not name.strip() or not isinstance(source, str) or not source.strip():
            raise ValueError("TLE name/source provenance required")
        for number, line in ((1, line1), (2, line2)):
            if (not isinstance(line, str) or len(line) != 69 or not line.isascii()
                    or not line.startswith(str(number)+" ") or not line[68].isdigit()
                    or checksum(line) != int(line[68])):
                raise ValueError("malformed TLE fixed columns/length/checksum")
        if line1[2:7] != line2[2:7] or not re.fullmatch(r"(?:\d{5}|[A-HJ-NP-Z]\d{4})", line1[2:7]):
            raise ValueError("NORAD catalog fields disagree or are invalid")
        norad = from_alpha5(line1[2:7])
        if norad < 1 or (expected_norad_id is not None and norad != expected_norad_id):
            raise ValueError("unexpected NORAD ID")
        # The C++ API is deliberately permissive; also use sgp4's strict Python
        # column parser before constructing the accelerated Satrec.
        twoline2rv(line1, line2, wgs72)
        satellite = Satrec.twoline2rv(line1, line2, WGS72)
        if (not 0 <= satellite.ecco < 1 or satellite.no_kozai <= 0
                or not 0 <= satellite.inclo <= 3.141592653589793):
            raise ValueError("invalid orbital element domain")
        year2 = int(line1[18:20])
        year = 1900+year2 if year2 >= 57 else 2000+year2
        day = Decimal(line1[20:32])
        if not 1 <= day < (367 if calendar.isleap(year) else 366):
            raise ValueError("invalid TLE epoch day")
        microseconds = int(((day-1)*Decimal(86400_000000)).to_integral_value())
        date = datetime(year, 1, 1, tzinfo=timezone.utc)+timedelta(microseconds=microseconds)
        epoch = UtcEpoch(date.strftime("%Y-%m-%dT%H:%M:%S.")+f"{date.microsecond:06d}Z")
        digest = sha256((line1+"\n"+line2).encode("ascii")).hexdigest()
        return cls(name.strip().removeprefix("0 "), norad, epoch, line1, line2, source, digest)

    def satrec(self):
        return Satrec.twoline2rv(self.line1, self.line2, WGS72)


def load_tles(path, *, source):
    """Preserve every element line verbatim (without newline); ignore blank lines.

    Explicit 2LE inputs get a derived 'NORAD <id>' name, not a claimed RF identity.
    Repeated IDs at DIFFERENT epochs are allowed; duplicate ID/epoch is rejected.
    """
    lines = [line for line in Path(path).read_text(encoding="ascii").splitlines() if line.strip()]
    records, index, seen = [], 0, set()
    while index < len(lines):
        if lines[index].startswith("1 "):
            name = "NORAD "+lines[index][2:7]
        else:
            name = lines[index]
            index += 1
        if index+1 >= len(lines):
            raise ValueError("incomplete TLE record")
        record = TleRecord.parse(name, lines[index], lines[index+1], source=source)
        key = (record.norad_id, record.epoch_utc.isot)
        if key in seen:
            raise ValueError("duplicate NORAD ID/TLE epoch; ambiguous archive")
        seen.add(key); records.append(record); index += 2
    if not records:
        raise ValueError("empty TLE archive")
    return tuple(records)


def select_tle(records, norad_id, epoch, archive, *, allow_future_tle=False):
    if isinstance(norad_id, bool) or not isinstance(norad_id, int) or norad_id < 1:
        raise ValueError("NORAD ID must be a positive integer")
    if not isinstance(allow_future_tle, bool):
        raise TypeError("allow_future_tle must be Boolean")
    records = tuple(records)
    if any(not isinstance(record, TleRecord) for record in records):
        raise TypeError("validated TleRecord archive required")
    choices = [r for r in records if r.norad_id == norad_id]
    if not choices:
        raise KeyError(f"NORAD {norad_id} not in archive")
    # Combining separately loaded archives can introduce conflicting element
    # sets at the same epoch. Never choose one by incidental input order.
    seen = {}
    for record in choices:
        prior = seen.setdefault(record.epoch_utc.isot, record.sha256)
        if prior != record.sha256:
            raise ValueError("conflicting TLEs for the same NORAD ID/epoch")
    ages = [(archive.elapsed_tai_seconds(r.epoch_utc, epoch), r) for r in choices]
    past = [(age, r) for age, r in ages if age >= 0]
    if past:
        return min(past, key=lambda x: x[0])[1]
    if not allow_future_tle:
        raise ValueError("no TLE at or before requested epoch")
    return min(ages, key=lambda x: abs(x[0]))[1]
