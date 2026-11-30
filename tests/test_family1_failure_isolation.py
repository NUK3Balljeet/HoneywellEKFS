import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from isolate_family1_failures import supported_score, CONTEXT

class FailureIsolationTests(unittest.TestCase):
    def test_singular_support_does_not_create_unobserved_information(self):
        p=np.zeros((15,15))
        p[0,0]=4
        error=np.zeros(15)
        error[0]=2
        score=supported_score(error,p)
        self.assertEqual(score["dof"],1)
        self.assertAlmostEqual(score["nees"],1)
        error[14]=.001
        altered=supported_score(error,p)
        self.assertEqual(altered["nees"],score["nees"])
        self.assertGreater(altered["null_error_scaled"],0)

    def test_acquisition_gate_preserves_fault_rejection_and_exposes_common_ambiguity(self):
        from types import SimpleNamespace
        import isolate_family1_failures as module
        r,v,rot,_,_=module.inertial_fixture("combined",1.,1.)
        fixture=SimpleNamespace(position=r,velocity=v,rotation=rot,
                                rf_visible=np.ones((2,5),dtype=bool))
        old=module.CONTEXT
        try:
            module.initialize(dict(rf=(module.Parameters(synthetic_carrier_hz=1625800000.),{},fixture)))
            rows=module.gating_diagnostic()
        finally:
            module.CONTEXT=old
        by_key={(r["fault"],r["strategy"]):r for r in rows}
        self.assertFalse(by_key["clean","narrow"]["accepted"])
        self.assertTrue(by_key["clean","broad_assumed"]["accepted"])
        self.assertFalse(by_key["one_track_200hz","coarse_split"]["eligible"])
        self.assertFalse(by_key["one_track_200hz","first_acquisition_bound"]["accepted"])
        self.assertTrue(by_key["common_800hz","coarse_split"]["accepted"])

    def test_ideal_zero_covariance_has_no_nees(self):
        score=supported_score(np.zeros(15),np.zeros((15,15)))
        self.assertEqual(score["dof"],0)
        self.assertEqual(score["null_error_scaled"],0)

if __name__=="__main__":unittest.main()

