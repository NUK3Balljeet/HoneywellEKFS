import unittest

import numpy as np

from tools.validate_family1_ekf import clock_observability, hac_covariance, inertial_replay


class Family1IntegrationTests(unittest.TestCase):
    def test_hac_preserves_window_gaps_and_covariance(self):
        means = np.array([[0., 1.], [2., 0.], [1., 4.], [6., 2.]])
        slots = np.array([0, 1, 12, 13])
        np.testing.assert_allclose(hac_covariance(means, slots, 0), np.cov(means.T)/len(means))
        result = hac_covariance(means, slots, 5)
        self.assertFalse(np.allclose(result, hac_covariance(means, np.arange(4), 5)))
        self.assertGreaterEqual(np.linalg.eigvalsh(result).min(), 0.)

    def test_frequency_gauges_with_free_transmitters(self):
        report = clock_observability(np.arange(5.), np.ones((5, 3), dtype=bool))
        self.assertEqual(report["known_tx"]["rank"], 2)
        self.assertEqual(report["free_tx_constants"]["dimension"] - report["free_tx_constants"]["rank"], 1)
        self.assertEqual(report["free_tx_trends"]["dimension"] - report["free_tx_trends"]["rank"], 2)

    def test_bias_subtraction_and_bias_state_are_equivalent(self):
        fit = np.diag([2e-12, 3e-12, 5e-12])
        records = [
            dict(estimate_radps=np.array([-.00015, 0., .00004]), groups={
                "training": dict(mean_covariance_rad2ps2={5: fit})}),
            dict(estimate_radps=np.array([-.00017, -.00005, -.00004])),
        ]
        experiment = inertial_replay(records)
        cases = experiment["configurations"]
        self.assertLess(experiment["max_B_D_navigation_difference"], 1e-10)
        self.assertLess(experiment["max_B_D_covariance_difference"], 1e-12)
        np.testing.assert_array_equal(cases["B"]["initial_state_bias_radps"], np.zeros(3))
        np.testing.assert_array_equal(cases["D"]["measurement_subtraction_radps"], np.zeros(3))
        np.testing.assert_array_equal(cases["B"]["measurement_subtraction_radps"], cases["D"]["initial_state_bias_radps"])
        self.assertTrue(all(row["scaled_min_eigenvalue"] > 0 for case in cases.values() for row in case["history"]))


if __name__ == "__main__":
    unittest.main()
