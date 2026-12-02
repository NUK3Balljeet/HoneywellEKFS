"""Identify acquisition-group messaging UWs on the primary messaging carrier.

IMS headers contain no spacecraft ID. Satellite ownership requires a unique
preceding track consistent with both carrier evolution and the 90 ms markers.
The anonymous paging header is also passed to the existing coarse clock.
"""
from dataclasses import dataclass, replace

from analysis.stationary_inputs import Event
from analysis.stationary_pilots import PilotInputs
from analysis.stationary_tones import CHANNEL7, FRAME, Owners, SPACING_HZ


CHANNEL11 = CHANNEL7 + 4*SPACING_HZ


@dataclass(frozen=True)
class MessagingHeader(Event):
    """Coarse clock event plus the measured RF for an eligible downlink UW."""
    received_rf: float | None = None


@dataclass(frozen=True)
class MessageEvent(Event):
    carrier_time_s: float = 0.


def message_owner(owners, header):
    if header.received_rf is None or abs(header.received_rf-CHANNEL11) > 45_000:
        return None
    event = MessageEvent("message", header.time_s, header.available_s,
                         hz=header.received_rf-CHANNEL11, carrier_hz=CHANNEL11,
                         carrier_time_s=header.time_s)
    sat = owners.identify(event)
    if sat is None:
        return None
    # Neighboring messaging channels can enter the same received RF band.
    # Any compatible alternate channel/track assignment vetoes this event.
    # Enumerate individual matches; two alternative owners also veto it.
    for carrier in (CHANNEL11-SPACING_HZ, CHANNEL11+SPACING_HZ):
        offset = header.received_rf-carrier
        if abs(offset) <= 45_000:
            other = replace(event, hz=offset, carrier_hz=carrier)
            if any(track.matches(other) for track in owners.tracks.values()):
                return None
    return replace(event, sat=sat)


class MessagingInputs(PilotInputs):
    full_slot_clock = True
    messaging = True

    def _paging(self):
        for event, row, frame in self._paging_packets():
            rf = (float(row["frequency_hz"]) if frame["direction"] == "DL"
                  and frame["access_code_ok"] == "1" else None)
            yield MessagingHeader(**vars(event), received_rf=rf)

    def _owned(self):
        owners = Owners()
        last_message = {}
        for event in super()._owned():
            if event.kind != "paging":
                owners.observe(event)
                yield event
                continue
            yield event
            message = message_owner(owners, event)
            if message is None:
                continue
            if message.time_s - last_message.get(message.sat, -float("inf")) < FRAME/2:
                continue
            last_message[message.sat] = message.time_s
            # IMS assignments never seed or extend tracks. A deletion is
            # applied downstream of ownership and upstream of pilot-noise learning.
            yield message
