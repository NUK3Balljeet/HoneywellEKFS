"""Bounded replay of delayed observations, including clock/uncertainty state."""
from bisect import bisect_left, bisect_right
from copy import deepcopy
import math


class LaggedReceiver:
    """Produce present-time fixes from every arrived packet inside the lag budget.

    Capture metadata records a two-second maximum lag for the decoder. The
    caller can supply another finite budget. Each saved checkpoint precedes
    exactly one event. Equal RF epochs keep their original availability order.
    Previously emitted estimates never change.
    """
    def __init__(self, receiver, max_lag_seconds=2.):
        if not math.isfinite(max_lag_seconds) or max_lag_seconds <= 0.:
            raise ValueError('max_lag_seconds must be positive and finite')
        self.service = receiver
        self.lag = max_lag_seconds
        self.catalog = self.nav.catalog
        # Per 90 ms frame, at most one retained measurement per tracked SV
        # on each of C3, C7, C11, plus the acquisition header on C11.
        self.capacity = 4*len(self.catalog.satellites)*(math.ceil(self.lag/.09)+2)
        self.epochs = []
        self.history = []
        self.last_available = -math.inf
        self.dropped_late_count = 0
        self.reorder_count = 0
        self.reprocessed_count = 0
        self.max_replayed = 0
        self.peak_history = 0

    @property
    def _main(self):
        # The integrity monitor owns a main receiver and deletion replicas.
        return getattr(self.service, 'receiver', self.service)

    @property
    def nav(self):
        return self._main.nav

    @property
    def clock(self):
        return self._main.clock

    @property
    def slots(self):
        return self._main.slots

    @property
    def before_clock(self):
        return self._main.before_clock

    def _apply(self, event):
        # SGP4 catalog entries are immutable and common to every replica.
        before = deepcopy(self.service, {id(self.catalog): self.catalog})
        self.epochs.append(event.time_s)
        self.history.append((before, event))
        self.service.receive(event)

    def receive(self, event):
        now = event.available_s
        if now < self.last_available or event.time_s > now:
            raise ValueError('Input must be causal and ordered by availability')
        self.last_available = now
        watermark = now-self.lag
        expired = bisect_left(self.epochs, watermark)
        if expired:
            del self.epochs[:expired]
            del self.history[:expired]
        if event.time_s < watermark:
            self.dropped_late_count += 1
            return
        if len(self.history) == self.capacity:
            raise ValueError('More events than the catalog and frame-rate budget allow')
        idx = bisect_right(self.epochs, event.time_s)
        if idx == len(self.history):
            self._apply(event)
        else:
            tail = self.history[idx:]
            self.service = tail[0][0]
            del self.history[idx:]
            del self.epochs[idx:]
            self._apply(event)
            for _, later in tail:
                self._apply(later)
            self.reorder_count += 1
            self.reprocessed_count += len(tail)
            self.max_replayed = max(self.max_replayed, len(tail))
        self.peak_history = max(self.peak_history, len(self.history))

    def output(self, tick):
        return self.service.output(tick)
