"""Real RF comparison regressions; these do not admit navigation measurements."""
import csv
import importlib.util
import json
from pathlib import Path
import unittest
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('real_orbit_comparison',ROOT/'tools/compare_real_iridium_orbit.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
OUT=ROOT/'docs/real_iridium_orbit_comparison/run_v2'

class RealOrbitComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary=json.loads((OUT/'summary.json').read_text())
        with (OUT/'observations.csv').open() as f:cls.rows=list(csv.DictReader(f))

    def test_approach_and_recession_signs(self):
        self.assertGreater(module.signed_doppler([7000000,0,0],[-100,0,0],np.zeros(3)),0)
        self.assertLess(module.signed_doppler([7000000,0,0],[100,0,0],np.zeros(3)),0)

    def test_holdout_does_not_change_offset(self):
        mask=np.array([True,True,False]);p=np.zeros(3)
        a=module.fit_offset(np.array([2.,4.,100.]),p,mask)
        b=module.fit_offset(np.array([2.,4.,-999.]),p,mask)
        self.assertEqual(a['offset_hz'],3)
        self.assertEqual(a['offset_hz'],b['offset_hz'])
        self.assertEqual(a['train_rms_hz'],b['train_rms_hz'])
        self.assertNotEqual(a['heldout_rms_hz'],b['heldout_rms_hz'])

    def test_real_residuals_recomputed_independently(self):
        residual=np.array([float(r['observed_received_minus_channel7_hz'])-float(r['predicted_fitted_lag_hz'])-self.summary['fitted']['offset_hz'] for r in self.rows])
        np.testing.assert_allclose(residual,[float(r['residual_hz']) for r in self.rows],atol=1e-9)
        for name in ['train','heldout']:
            mask=np.array([r['split']==name for r in self.rows])
            self.assertAlmostEqual(float(np.sqrt(np.mean(residual[mask]**2))),self.summary['fitted'][name+'_rms_hz'],places=8)

    def test_selection_precedes_capture_and_has_valid_checksum(self):
        from honeywell_nav.orbits.tle import TleRecord
        r=TleRecord.parse('NORAD 43931',self.summary['selected_line1'],self.summary['selected_line2'],source=module.SOURCE)
        self.assertEqual(r.sha256,self.summary['selected_tle_sha256'])
        self.assertLess(r.epoch_utc.isot,self.summary['capture_start_hypothesis'])
        self.assertLess(self.summary['tle_age_start_days'],3)
        with (OUT/'tle_inventory.csv').open() as f:inventory=list(csv.DictReader(f))
        preceding=[r for r in inventory if r['epoch_utc']<=self.summary['capture_start_hypothesis']]
        self.assertEqual(max(r['epoch_utc'] for r in preceding),self.summary['selected_tle_epoch'])
        self.assertEqual(len(inventory),10)

    def test_exact_existing_sgp4_frame_replay(self):
        from honeywell_nav.orbits.tle import TleRecord
        from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
        from honeywell_nav.orbits.propagation import OrbitPropagator
        from honeywell_nav.frames import geodetic_to_ecef
        d=ROOT/'tests/data/orbits'
        frames=ArchivedTimeFrames(d/'finals2000A.all',d/'Leap_Second.dat',allow_predictive_eop=True,provenance='Replay existing archived frame inputs')
        record=TleRecord.parse('43931',self.summary['selected_line1'],self.summary['selected_line2'],source=module.SOURCE)
        with (OUT/'prediction_states.csv').open() as f:row=next(csv.DictReader(f))
        state=OrbitPropagator(frames,maximum_tle_age_days=3).propagate(record,UtcEpoch(row['prediction_utc']))
        receiver=geodetic_to_ecef(*np.deg2rad([44.987777,-93.234399]),0)
        hz=module.signed_doppler(state.position_e_m,state.velocity_e_mps,receiver)
        self.assertAlmostEqual(hz,float(row['predicted_doppler_hz']),places=6)

    def test_unverified_data_remains_rejected(self):
        for key in ['utc_anchor_verified','identity_verified','navigation_admissible']:self.assertIs(self.summary[key],False)
        self.assertIsNone(self.summary['total_frequency_uncertainty_hz'])
        self.assertTrue(all(r['navigation_admissible']=='False' for r in self.rows))
        self.assertTrue(self.summary['eop_diagnostics']['predictive_eop'])

    def test_split_and_original_independent_selection(self):
        source=[json.loads(s) for s in (ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl').read_text().splitlines()]
        eligible={r['observation_id'] for r in source if r['protocol_identity_validated'] and r['internal_satellite_id']==67 and r['valid_frequency_consistency'] and r['autocorrelation_crosscheck_pass']}
        self.assertEqual({r['observation_id'] for r in self.rows},eligible)
        self.assertEqual([r['split'] for r in self.rows],['train' if i%2==0 else 'heldout' for i in range(len(self.rows))])

    def test_timing_sign_and_interpolation_accuracy(self):
        self.assertEqual(module.epoch(42.5).isot,'2026-10-30T23:59:42.500000Z')
        self.assertLess(self.summary['interpolation_exact_prediction_max_difference_hz'],.001)
        self.assertGreater(self.summary['fitted_lag_s'],40)
        self.assertLess(self.summary['fitted_lag_s'],45)

if __name__=='__main__':unittest.main()
