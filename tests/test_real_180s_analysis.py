import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from analyze_real_180s import metrics,acf,spectral_allowed


class RealAnalysisTests(unittest.TestCase):
    def test_drift_has_units_per_minute(self):
        t=np.arange(61.);m=metrics(t,2*t+4)
        self.assertAlmostEqual(m['slope_per_min'],120)
        self.assertLess(m['detrended_std'],1e-12)

    def test_uniformity_gate_refuses_gap_and_reset(self):
        t=np.arange(300)*.12
        self.assertTrue(spectral_allowed(t))
        t[150:]+=1;self.assertFalse(spectral_allowed(t))
        self.assertFalse(spectral_allowed(np.zeros(300)))

    def test_constant_autocorrelation_is_undefined(self):
        self.assertIsNone(acf(np.ones(300)))
        self.assertAlmostEqual(acf(np.arange(100.))[0],1)

    def test_metrics_refuses_clock_repair(self):
        with self.assertRaises(ValueError):metrics([0,1,0],[1,2,3])
