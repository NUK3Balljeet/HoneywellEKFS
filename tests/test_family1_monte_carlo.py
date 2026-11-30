import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from run_family1_monte_carlo import inertial_fixture, navigation_truth
from summarize_family1_monte_carlo import bootstrap_ratio, chi_mean_expectation, wilson


class MonteCarloValidationTests(unittest.TestCase):
    def test_nis_ratio_retains_variable_degrees_of_freedom(self):
        np.testing.assert_allclose(bootstrap_ratio([0, 4, 18], [0, 2, 9]), [2, 2])
        lo, hi = chi_mean_expectation(200*17)
        self.assertLess(lo, 1)
        self.assertGreater(hi, 1)
        lo, hi = wilson(190, 200)
        self.assertLess(lo, .95)
        self.assertGreater(hi, .95)

    def test_trajectory_fixtures_distinguish_translation_and_rotation(self):
        t = np.array([0., 1., 2.])
        r,v,a,*_ = navigation_truth(t, "velocity")
        np.testing.assert_allclose(np.diff(r,axis=0),v[:-1],atol=1e-9)
        np.testing.assert_array_equal(a,np.zeros_like(a))
        _,_,a,*_ = navigation_truth(t, "accelerating")
        np.testing.assert_allclose(np.linalg.norm(a,axis=1),.15)
        _,_,_,_,turning = inertial_fixture("turning",2,1.)
        np.testing.assert_allclose(turning[:,2],turning[0,2])
        self.assertGreater(turning[0,2], .024)


if __name__ == "__main__":
    unittest.main()
