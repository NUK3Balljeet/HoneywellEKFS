import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from validate_experiment_b import C, FS, F0, covariance_diagnostic, nuisance, signed_doppler


class ExperimentBValidationTests(unittest.TestCase):
    def test_doppler_sign_and_units(self):
        position = np.array([[1000., 0., 0.], [1000., 0., 0.]])
        velocity = np.array([[100., 0., 0.], [-100., 0., 0.]])
        np.testing.assert_allclose(signed_doppler(position, velocity, np.zeros(3)),
                                   [-100 * F0 / C, 100 * F0 / C])

    def test_holdout_does_not_choose_uncertainty_or_adjust_nuisance(self):
        t = np.array([0., 1., 3., 7., 12., 20., 25.])
        e = np.array([0., 1., 3., 2., 3., 2., 1.])
        train = t < 15
        changed = e + 100 * ~train
        for slope in (False, True):
            self.assertTrue(np.array_equal(nuisance(t, e, train, slope)[train],
                                           nuisance(t, changed, train, slope)[train]))
        first = covariance_diagnostic(t, e, train)
        second = covariance_diagnostic(t, changed, train)
        self.assertEqual(first['chosen'], second['chosen'])
        for a, b in zip(first['candidates'], second['candidates']):
            self.assertEqual(a['marginal_sigma_hz'], b['marginal_sigma_hz'])
            self.assertEqual(a['train_nll_per_packet'], b['train_nll_per_packet'])
            self.assertNotEqual(a['holdout_nll_per_packet'], b['holdout_nll_per_packet'])

    def test_replay_release(self):
        path = ROOT / 'docs/experiment_b_validation/results.json'
        sessions = json.loads(path.read_text(encoding='utf-8'))['sessions']
        for name, mode, expected, geometry_rms in [
            ('five_minute', 'M1', 14.4053, 144.419),
            ('ten_minute', 'M2', 21.8338, 82.168),
        ]:
            session = sessions[name]
            score = session['model_scores'][mode]
            self.assertAlmostEqual(score['nuisance']['holdout']['rms_hz'], expected, places=3)
            self.assertAlmostEqual(score['geometry']['holdout']['rms_hz'], geometry_rms, places=2)
            tracks = session['tracks'].values()
            self.assertEqual(sum(len(track['samples']) for track in tracks), session['strict_rows'])
            for track in tracks:
                self.assertFalse(track['navigation_admitted'])
                self.assertIsNone(track['covariance_admitted'])
                for sample in track['samples']:
                    self.assertAlmostEqual(sample['index'] / FS, sample['nominal_s'])
                    self.assertAlmostEqual(sample['observed_offset_hz'] -
                                           sample['nuisance_prediction_hz'], sample['residual_hz'])


if __name__ == '__main__':
    unittest.main()
