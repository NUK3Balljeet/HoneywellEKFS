"""Sensitivity to an uncalibrated broadcast epoch and to deleting each transmitter.

Each replica starts immediately before its first omitted satellite packet.
No history is replayed. The number of replicas is capped by the orbit catalog.
Anonymous paging, association and the pilot noise model are shared inputs.
"""
from copy import deepcopy
import math

import numpy as np


class SatelliteIntegrity:
    def __init__(self, receiver):
        self.receiver = receiver
        self.replicas = {}
        self.epoch_variance = receiver.nav.P[5, 5]

    def receive(self, event):
        if event.kind != 'paging' and event.sat not in self.replicas:
            # The catalog has immutable compiled SGP4 objects. All filters
            # evaluate the same public orbit, with their own fitted corrections.
            catalog = self.receiver.nav.catalog
            self.replicas[event.sat] = deepcopy(self.receiver, {id(catalog): catalog})
        for sat, replica in self.replicas.items():
            if sat != event.sat:
                replica.receive(event)
        self.receiver.receive(event)

    def output(self, tick):
        main = self.receiver.nav
        row = main.output(tick)
        # Gaussian conditional receiver covariance at a fixed payload epoch.
        epoch_var = main.P[5, 5]
        sensitivity = main.P[:2, 5] / epoch_var
        conditional = main.P[:2, :2] - epoch_var*np.outer(sensitivity, sensitivity)

        if len(self.replicas) >= 2:
            # Compare replicates at the SAME epoch so epoch uncertainty is not
            # counted again in the delete-one-satellite jackknife variance.
            estimates = []
            for replica in self.replicas.values():
                nav = replica.nav
                slope = nav.P[:2, 5] / nav.P[5, 5]
                estimates.append(nav.x[:2] + slope*(main.x[5]-nav.x[5]))
            centered = np.asarray(estimates) - np.mean(estimates, axis=0)
            n = len(estimates)
            empirical = ((n-1.)/n) * centered.T @ centered
            # Keep the larger directional variance in coordinates whitened
            # by the model. Simply adding these matrices would count noise twice.
            chol = np.linalg.cholesky(conditional)
            tmp = np.linalg.solve(chol, empirical)
            white = np.linalg.solve(chol, tmp.T)
            values, axes = np.linalg.eigh((white + white.T)*.5)
            transform = chol @ axes
            conditional = (transform * np.maximum(values, 1.)) @ transform.T

        # Type B uncertainty for the *absolute* orbital payload epoch. No
        # independent epoch calibration is supplied. Carry the predeclared
        # external epoch range through the measured local sensitivity. This
        # estimate is conditional on that range and is not a protection bound.
        reported = conditional + self.epoch_variance*np.outer(sensitivity, sensitivity)
        # Convert the fixed regional chart in metres to EN at the current fix.
        east = row[3]/math.sqrt(main.P[0, 0])
        north = row[4]/math.sqrt(main.P[1, 1])
        return (*row[:3], east*math.sqrt(reported[0, 0]), north*math.sqrt(reported[1, 1]),
                east*north*reported[0, 1])
