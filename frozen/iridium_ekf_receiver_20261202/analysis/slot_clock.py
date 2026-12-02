"""Clock refinement from the unique word in a verified full-length IRA.

Figure 1, doi:10.3390/electronics9010037, places a 1 ms guard before
the 20.32 ms simplex slot. At 25 ksym/s, 888 validated encoded bits occupy
17.76 ms, leaving precisely the 2.56 ms pilot. gr-iridium timestamps the
center of the first UW symbol. Absolute UTC remains conditional on the
Era-3 grid alignment used in clock_solution, and on equipment group delay.
"""
import numpy as np

from clock_solution.clock import C, ERA, wrap

FRAME_S = .09
UW_CENTER_S = .001 + .00256 + .5 / 25000


class SlotClock:
    def __init__(self, zero_utc):
        self.grid = wrap(zero_utc - ERA, FRAME_S)
        self.anchor_s = None
        self.bias_s = None
        self.count = 0

    def correction(self, time_s, paging_s, crystal_mps):
        if self.anchor_s is None:
            return paging_s
        estimate = self.bias_s + crystal_mps*(time_s-self.anchor_s)/C
        return paging_s + wrap(estimate-paging_s, FRAME_S)

    def observe(self, event, paging_s, receiver_m, catalog):
        # The paging solution resolves the whole 90 ms ambiguity. The
        # Earth-rotation/retardation approximation in this clock-only range is
        # below one microsecond here, even a 20 km receiver error is <67 us.
        satellite_m, _, _ = catalog.state(event.sat, event.time_s-paging_s)
        propagation = np.linalg.norm(satellite_m-receiver_m)/C
        stamped_phase = self.grid + event.time_s % FRAME_S
        self.bias_s = paging_s + wrap(stamped_phase - UW_CENTER_S - propagation - paging_s, FRAME_S)
        self.anchor_s = event.time_s
        self.count += 1
