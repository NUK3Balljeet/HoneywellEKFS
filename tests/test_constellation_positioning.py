"""Historical pool matching and blind multi-satellite orchestration checks."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
for name in ('tools','src','.audit_dependencies'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from match_iridium_constellation import parse_history,closest_sets,epoch
from run_multisatellite_static_positioning import MultiFit,choose_record
from test_real_static_positioning import analytic_model

MATCH=ROOT/'docs/stage96_constellation'
FIT=ROOT/'docs/stage96_multisatellite_release'
TLE=Path('C:/Users/vardh/Downloads/iridium_constellation_oct29_31_2026.txt')


class ConstellationPositioningTests(unittest.TestCase):
    def test_full_history_strict_parse_duplicates_and_conflicts_retained(self):
        raw,groups,locations=parse_history(TLE)
        self.assertEqual(len(raw),1021);self.assertEqual(len(groups),105)
        self.assertEqual(sum(len(g) for g in groups.values()),956)
        self.assertEqual(sum(len(v) for v in locations.values()),1021)
        conflicts={}
        for sid,group in groups.items():
            for r in group:conflicts.setdefault((sid,r.epoch_utc.isot),set()).add(r.sha256)
        self.assertTrue(any(len(v)>1 for v in conflicts.values()))

    def test_two_line_and_named_three_line_records_share_parser(self):
        raw,_,_=parse_history(TLE);r=raw[0]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'mixed.tle'
            p.write_text(r.line1+'\n'+r.line2+'\n0 NAMED SPACECRAFT\n'+r.line1+'\n'+r.line2+'\n')
            records,groups,where=parse_history(p)
            self.assertEqual(len(records),2);self.assertEqual(len(groups[r.norad_id]),1)
            self.assertEqual(len(where[r.sha256]),2)

    def test_nearest_midpoint_selection_explicitly_can_use_future(self):
        _,groups,_=parse_history(TLE)
        selected=closest_sets(groups[42809],epoch('five_minute',150))
        self.assertEqual(selected[0].epoch_utc.isot,'2026-10-31T01:23:06.925920Z')
        self.assertGreater(selected[0].epoch_utc.isot,epoch('five_minute',150).isot)

    def test_all_five_catalog_matches_and_alternative_margins(self):
        associations=json.loads((MATCH/'associations.json').read_text())
        expected={'five_minute':{'67':43931,'71':42809},'ten_minute':{'65':43925,'72':43927,'99':42962}}
        for session,ids in expected.items():
            for sid,norad in ids.items():
                r=associations[session]['tracks'][sid]
                self.assertEqual(r['best_norad_id'],norad);self.assertLess(r['position_RMS_km'],3)
                self.assertGreater(r['second_best_RMS_km'],100)
                self.assertTrue(r['unique_within_supplied_catalog_and_time_envelope'])
        self.assertIsNone(associations['five_minute']['tracks']['71']['interval_velocity_difference_RMS_km_per_s'])

    def fixture(self):
        model=analytic_model();t=np.linspace(60,290,35);model.internal_ids=np.where(np.arange(35)%2,65,99)
        train=np.arange(35)<23;p=np.array([25.,30.,.2,10.]);pred=model.predict(t,p)[0]
        y=pred+np.where(model.internal_ids==65,7,-3)+.2*(t-np.mean(t[train]))
        return model,t,train,p,y

    def test_individual_transmitter_intercepts_and_common_drift(self):
        model,t,train,p,y=self.fixture();fit=MultiFit(model,t,y,train)
        coef=fit.coefficients(model.predict(t,p)[0])
        np.testing.assert_allclose(coef,[7,-3,.2],atol=1e-8)
        changed=y.copy();changed[~train]+=10000
        other=MultiFit(model,t,changed,train)
        np.testing.assert_allclose(fit.residual(p),other.residual(p),atol=1e-10)

    def test_multisatellite_projected_jacobian(self):
        model,t,train,p,y=self.fixture();fit=MultiFit(model,t,y,train);j=fit.jacobian(p)
        for i,eps in enumerate([1e-4,1e-4,1e-4,1e-3]):
            d=np.eye(4)[i]*eps;numeric=(fit.residual(p+d)-fit.residual(p-d))/(2*eps)
            np.testing.assert_allclose(j[:,i],numeric,rtol=2e-4,atol=3e-6)

    def test_no_visible_solution_is_not_silently_accepted(self):
        r=choose_record([dict(success=True,minimum_train_elevation_deg=-5,train_rms_hz=1)])
        self.assertFalse(r['physical_visibility_satisfied']);self.assertFalse(r['navigation_admitted'])

    def test_receiver_reference_only_after_frozen_session_fits(self):
        import inspect
        from run_multisatellite_static_positioning import run
        text=inspect.getsource(run)
        self.assertLess(text.index("save(out/'blind_results.json'"),text.index('evaluation=evaluate_after_freeze('))
        policy=json.loads((FIT/'policy.json').read_text())
        self.assertFalse(policy['sessions_linked']);self.assertEqual(policy['production_admitted'],0)


if __name__=='__main__':unittest.main()
