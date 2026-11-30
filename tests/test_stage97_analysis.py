"""Clock coupling, nuisance projection, holdout isolation and release invariants."""
import csv
import inspect
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
for n in ('tools','src','.audit_dependencies'):sys.path.insert(0,str(ROOT/n))
import numpy as np
from stage97_common import correct_sample_clock,TUNER,FrequencyFit,complexity,data,table_union,read_fit_checkpoint
from test_real_static_positioning import analytic_model

class Stage97Tests(unittest.TestCase):
    def fixture(self):
        m=analytic_model();t=np.linspace(60,290,35);m.internal_ids=np.where(np.arange(35)%2,65,99)
        tr=np.arange(35)<23;p=np.array([25.,30.,.2,10.]);g=m.predict(t,p)[0]
        y=g+np.where(m.internal_ids==65,7,-3)+np.where(m.internal_ids==65,.2,-.1)*(t-t[tr].mean())
        return m,t,tr,p,g,y
    def test_sample_clock_corrects_time_and_IF_together(self):
        t,f=correct_sample_clock([300],[TUNER+400000],100)
        self.assertAlmostEqual(t[0],300/1.0001);self.assertAlmostEqual(f[0],TUNER+400040)
    def test_invalid_sample_rate_rejected(self):
        with self.assertRaises(ValueError):correct_sample_clock([0],[TUNER],-1000000)
    def test_nominal_samples_are_not_measured_rate(self):
        for s in ('five_minute','ten_minute'):
            rows,t,rf,tr=data(s);self.assertEqual(sum(tr),2*len(rows)//3)
            np.testing.assert_allclose(t,[r['integration_epoch_complex_sample']/2400000 for r in rows])
    def test_satellite_slopes_recovered_and_holdout_excluded(self):
        m,t,tr,p,g,y=self.fixture();a=FrequencyFit(m,t,y,tr,mode='M2')
        np.testing.assert_allclose(a.coefficients(g),[7,-3,.2,-.1],atol=1e-8)
        y[~tr]+=9999;b=FrequencyFit(m,t,y,tr,mode='M2')
        np.testing.assert_allclose(a.residual(p),b.residual(p),atol=1e-9)
    def test_projected_M2_jacobian_matches_difference(self):
        m,t,tr,p,g,y=self.fixture();f=FrequencyFit(m,t,y,tr,mode='M2')
        for i,e in enumerate([1e-4,1e-4,1e-4,1e-3]):
            d=np.eye(4)[i]*e
            np.testing.assert_allclose(f.jacobian(p)[:,i],(f.residual(p+d)-f.residual(p-d))/(2*e),atol=3e-6,rtol=2e-4)
    def test_complexity_penalizes_parameters_at_equal_rss(self):
        self.assertGreater(complexity(100,30,8)['BIC'],complexity(100,30,4)['BIC'])
        self.assertIsNone(complexity(100,8,7)['AICc'])
    def test_heterogeneous_export_and_checkpoint_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.csv';table_union(p,[dict(a=1,model='M2'),dict(a=2,extra=True)])
            r=read_fit_checkpoint(p);self.assertEqual(r[1]['extra'],True);self.assertIsNone(r[0]['extra'])
    def test_reference_evaluation_follows_freeze(self):
        from run_stage97_static import run
        s=inspect.getsource(run)
        self.assertLess(s.index("save(out/'blind_results.json'"),s.index('evaluation=evaluate_after_freeze('))
    def test_release_has_no_calibrated_covariance_or_admission(self):
        b=json.loads((ROOT/'docs/stage97_static_release/blind_results.json').read_text())
        for r in b.values():
            self.assertIsNone(r['calibrated_position_covariance']);self.assertEqual(r['production_admitted'],0)
            self.assertIsNone(r['primary']['receiver_constant_offset_hz'])
    def test_frozen_hash_survives_postprocessing(self):
        from match_iridium_constellation import digest
        b=ROOT/'docs/stage97_static_release/blind_results.json'
        r=json.loads((ROOT/'docs/stage97_frequency/summary.json').read_text())
        self.assertEqual(digest(b),r['blind_sha256_before']);self.assertEqual(r['blind_sha256_before'],r['blind_sha256_after'])

if __name__=='__main__':unittest.main()
