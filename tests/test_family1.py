import unittest
from pathlib import Path

import numpy as np

from honeywell_nav.family1 import (
    fractional_frequency, gyro_initialization, subtract_bias, subtract_delay,
    timing_intervals,
)
from honeywell_nav.family1.imu import adjacent_output_stability, block_stats, timing
from honeywell_nav.family1.rf import replay


class CalibrationTests(unittest.TestCase):
    def test_frequency_units_and_delay_sign(self):
        np.testing.assert_allclose(fractional_frequency([-1600, 16], 1.6e9) * 1e6, [-1, .01])
        self.assertAlmostEqual(subtract_delay(75, .04), 74.96)
        with self.assertRaises(ValueError):
            subtract_delay(75, -.04)
        with self.assertRaises(ValueError):
            fractional_frequency(1, 0)

    def test_body_gyro_prior_matches_measurement_correction(self):
        rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        bias, covariance = gyro_initialization([1, 2, 3], np.diag([2, 4, 6]), rotation)
        np.testing.assert_array_equal(bias, [-2, 1, 3])
        np.testing.assert_array_equal(covariance, np.diag([4, 2, 6]))
        np.testing.assert_array_equal(
            rotation @ subtract_bias([1, 2, 4], [1, 2, 3]),
            subtract_bias(rotation @ [1, 2, 4], bias))
        with self.assertRaises(ValueError):
            gyro_initialization(bias, covariance, -np.eye(3))

    def test_rollover_missing_row_and_reset(self):
        dt, steps, roll = timing_intervals([2**32-12000, 28000, 148000, 3000], [20, 21, 24, 1])
        np.testing.assert_allclose(dt, [.04, .12, -.145])
        np.testing.assert_array_equal(steps, [1, 3, -23])
        np.testing.assert_array_equal(roll, [True, False, False])

    def test_host_step_is_separate_from_mcu_timing(self):
        seconds = np.arange(0, 300, .04)
        data = dict(t_us=np.rint(seconds * 1e6), seq=np.arange(len(seconds)))
        host = seconds * (1 + 400e-6) - 8 * (seconds >= 150)
        elapsed, dt, continuous, info = timing(data, host)
        self.assertAlmostEqual(elapsed[-1], seconds[-1])
        self.assertTrue(continuous.all())
        np.testing.assert_array_equal(dt, np.full(len(dt), .04))
        self.assertAlmostEqual(info["host_minus_device_rate_ppm"]["median"], 400, places=5)
        self.assertTrue(info["events"][0]["host_discontinuity"])
        self.assertEqual(info["missing_sequence_numbers"], 0)

    def test_scalar_stats_and_no_pair_across_pause(self):
        values = np.array([[0], [2], [100], [102]], dtype=float)
        blocks = [slice(None, 2), slice(2, 4)]
        stats = block_stats(values, blocks)
        np.testing.assert_array_equal(stats["mean"], [51])
        np.testing.assert_array_equal(stats["covariance_of_mean_conditional"], [[2500]])
        result = adjacent_output_stability(values, [slice(0, 4)], np.array([.04, .23, .04]))
        self.assertEqual(result["pair_count"], 2)
        np.testing.assert_allclose(result["difference_rms_over_sqrt2"], [np.sqrt(2)])

    def test_frozen_rf_replay_matches_stage98_and_preserves_ambiguity(self):
        root = Path(__file__).resolve().parents[1]
        results, _ = replay(root)
        for r in results.values():
            self.assertIsNone(r["receiver_oscillator_estimate"])
            self.assertIsNone(r["satellite_frequency_estimate"])
            previous = next(x for x in r["stage98_physical_correction_replay"] if x["model"] == r["model"])
            self.assertAlmostEqual(r["comparison"]["heldout"]["with_nuisance_rms_hz"],
                                   float(previous["corrected_heldout_RMS_hz"]))
            self.assertEqual(previous["corrected_heldout_RMS_hz"], previous["uncorrected_heldout_RMS_hz"])


if __name__ == "__main__":
    unittest.main()
