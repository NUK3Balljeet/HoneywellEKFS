"""Lossless binary-line adapter for numeric-frequency iridium-toolkit output.

Field interpretation follows upstream FORMAT.md (see REAL_IRIDIUM_DATA.md).
File-relative reception times are seconds, never UTC. Frequencies are estimated
received burst centers, NOT Doppler. A clean header is not EKF eligibility.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path
import re
from typing import BinaryIO, Iterator
from zipfile import ZipFile


@dataclass(frozen=True)
class ParsedRecord:
    source_filename: str
    archive_filename: str | None
    line_number: int
    raw_bytes: bytes  # Includes original newline; lossless even for invalid UTF-8.
    message_type: str | None
    recording_token: str | None
    relative_time_s: float | None
    estimated_burst_frequency_hz: float | None
    confidence_percent: float | None
    signal_dbfs: float | None
    noise_dbfs: float | None
    snr_db: float | None
    symbol_count: int | None
    direction: str | None
    internal_satellite_id: int | None
    correction_counts: tuple[int, ...] | None
    payload: str
    error_flags: tuple[str, ...]
    rejection_reasons: tuple[str, ...]

    @property
    def raw_text(self) -> str:
        """UTF-8 with surrogateescape; encode with the same handler to round-trip."""
        return self.raw_bytes.decode("utf-8", errors="surrogateescape")

    @property
    def header_valid(self) -> bool:
        """Complete numeric header, independent of payload validity/decoding."""
        header_errors = {"invalid_relative_time", "invalid_burst_frequency", "invalid_confidence",
                         "invalid_signal_levels", "invalid_signal", "invalid_noise", "invalid_snr",
                         "invalid_symbol_count", "invalid_direction", "unsupported_channelized_frequency",
                         "malformed_header", "malformed_missing_length_direction", "invalid_utf8"}
        return self.relative_time_s is not None and not header_errors.intersection(self.rejection_reasons)

    @property
    def integration_blockers(self) -> tuple[str, ...]:
        # Intentionally no conversion to SatelliteState / Acquisition / DopplerBatch.
        return ("unverified_absolute_epoch", "unverified_satellite_association",
                "unknown_nominal_carrier", "unverified_frequency_calibration",
                "missing_frequency_covariance", "missing_satellite_ecef_state")


def parse_line(raw: bytes, *, source_filename: str, line_number: int,
               archive_filename: str | None = None) -> ParsedRecord:
    """Parse one physical line. Malformed/diagnostic lines remain records.

    Rejection reasons concern interpretation/decoder quality; they do not delete
    frequency diagnostics. Corrected frames are marked, not automatically discarded.
    Channelized frequency tokens are retained but deliberately not converted to Hz.
    """
    if not isinstance(raw, bytes):
        raise TypeError("binary input required to preserve original bytes")
    if not source_filename or isinstance(line_number, bool) or not isinstance(line_number, int) or line_number < 1:
        raise ValueError("source filename and one-based line number required")
    text = raw.decode("utf-8", errors="surrogateescape")
    fields = text.strip().split(maxsplit=8)
    reasons, flags = [], []
    if any(0xdc80 <= ord(c) <= 0xdcff for c in text):
        reasons.append("invalid_utf8")
    msg = fields[0][:-1] if fields and re.fullmatch(r"[A-Z0-9]+:", fields[0]) else None
    token = fields[1] if len(fields) > 1 else None
    payload = fields[8] if len(fields) == 9 else ""
    time = freq = conf = signal = noise = snr = symbols = direction = sat = corrections = None

    def number(value, name, *, minimum=None, maximum=None):
        try:
            result = float(Decimal(value))
            if not math.isfinite(result) or (minimum is not None and result < minimum) or (maximum is not None and result > maximum):
                raise ValueError()
            return result
        except (ValueError, InvalidOperation, OverflowError):
            reasons.append("invalid_"+name)
            return None

    if msg is None or len(fields) < 8:
        reasons.append("malformed_header")
    else:
        time_ms = number(fields[2], "relative_time", minimum=0)
        time = None if time_ms is None else time_ms/1000.0
        if "|" in fields[3]:
            reasons.append("unsupported_channelized_frequency")
        else:
            freq = number(fields[3], "burst_frequency", minimum=0)
            if freq == 0:
                reasons.append("invalid_burst_frequency")
                freq = None
        if fields[4].endswith("%"):
            conf = number(fields[4][:-1], "confidence", minimum=0, maximum=100)
        else:
            reasons.append("invalid_confidence")
        levels = fields[5].split("|")
        if len(levels) == 3:
            signal, noise, snr = (number(x, label) for x, label in zip(
                levels, ("signal", "noise", "snr")))
        else:
            reasons.append("invalid_signal_levels")
        # Access-code failures in these REAL logs omit length/direction entirely.
        # Do not mistake their binary payload words for a giant symbol count.
        if not re.fullmatch(r"[A-Z?]+", fields[7]):
            reasons.append("malformed_missing_length_direction")
            payload = text.strip().split(maxsplit=6)[6]
        else:
            if re.fullmatch(r"\d+", fields[6]):
                symbols = int(fields[6])
            else:
                reasons.append("invalid_symbol_count")
            direction = fields[7]
            if direction not in ("DL", "UL"):
                reasons.append("invalid_direction")
            elif direction == "UL":
                reasons.append("uplink_not_satellite_downlink")
        match = re.search(r"-e(\d{3})$", token)
        if match:
            corrections = tuple(int(x) for x in match[1])
            if any(corrections):
                flags.append("corrected_bits")
        if msg in ("IRA", "IBC"):
            ids = re.findall(r"\bsat:(\d+)\b", payload)
            if len(ids) == 1:
                sat = int(ids[0])
                if not 0 <= sat <= 127:
                    reasons.append("invalid_internal_satellite_id")
            elif len(ids) > 1:
                reasons.append("invalid_ambiguous_internal_satellite_id")
            else:
                reasons.append("missing_internal_satellite_id")
            if re.search(r"\balt=-6355\b", payload) or re.search(r"xyz=\([+\-]?0+,[+\-]?0+,[+\-]?0+\)", payload):
                reasons.append("invalid_decoded_geometry")
    # These checks also apply to diagnostic lines without a valid header.
    upper = text.upper()
    for marker, reason in (("ERR:", "decoder_error"), ("TRUNCATED", "truncated"),
                           ("UNCLEAN", "unclean"), ("ACCESS CODE MISSING", "access_code_missing")):
        if marker in upper:
            flags.append(reason)
            reasons.append(reason)
    return ParsedRecord(source_filename, archive_filename, line_number, raw, msg,
                        token, time, freq, conf, signal, noise, snr, symbols,
                        direction, sat, corrections, payload, tuple(flags),
                        tuple(dict.fromkeys(reasons)))


def iter_records(stream: BinaryIO, *, source_filename: str,
                 archive_filename: str | None = None) -> Iterator[ParsedRecord]:
    """Stream every line in original order; no filtering or deduplication."""
    for line, raw in enumerate(stream, 1):
        yield parse_line(raw, source_filename=source_filename, line_number=line,
                         archive_filename=archive_filename)


def read_log(path) -> Iterator[ParsedRecord]:
    path = Path(path)
    with path.open("rb") as stream:
        yield from iter_records(stream, source_filename=str(path))


def read_zip_log(archive, member: str) -> Iterator[ParsedRecord]:
    """Read a named member without extraction; reject duplicate ZIP names."""
    with ZipFile(archive, "r") as source:
        if source.namelist().count(member) != 1:
            raise ValueError("exactly one matching archive member required")
        with source.open(member, "r") as stream:
            yield from iter_records(stream, source_filename=member,
                                    archive_filename=str(Path(archive)))
