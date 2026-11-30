"""Offline static fitting: no truth inputs or production admission."""
import importlib.util
from pathlib import Path
import unittest
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.audit_dependencies'))
import numpy as np
from scipy.interpolate import CubicSpline

spec=importlib.util.spec_from_file_location('static_positioning',ROOT/'tools/run_real_static_positioning.py')
app=importlib.util.module_from_spec(spec);sys.modules[spec.name]=app;spec.loader.exec_module(app)


def analytic_model():
    # Explicit mathematical fixture; not a historical orbit or RF replacement.
    model=object.__new__(app.PassModel)
    t=np.arange(-65,365.01,.5); w=.0011
    r=np.column_stack((7150000*np.cos(t*w),7150000*np.sin(t*w)*.4,7150000*np.sin(t*w)*np.sqrt(.84)))
    v=np.column_stack((-7150000*w*np.sin(t*w),7150000*w*np.cos(t*w)*.4,7150000*w*np.cos(t*w)*np.sqrt(.84)))
    model.position=CubicSpline(t,r,extrapolate=False);model.velocity=CubicSpline(t,v,extrapolate=False)
    return model


class RealStaticPositioningTests(unittest.TestCase):
    def test_frozen_selection_and_chronological_counts(self):
        rows=app.load_observations()
        self.assertEqual(len(rows),35)
        self.assertTrue(all(r['internal_satellite_id']==67 and not r['navigation_admissible'] for r in rows))
        self.assertLess(rows[22]['relative_time_hypothesis_s'],rows[23]['relative_time_hypothesis_s'])

    def test_static_coarse_matches_production_doppler_and_jacobian(self):
        from honeywell_nav.doppler import SatelliteState,DopplerModel
        from honeywell_nav.state import OscillatorState
        m=analytic_model(); t=np.array([20.,80.,150.]); p=[22.,37.,1.,5.]
        y,h,r,v,receiver=m.predict(t,p)
        state=OscillatorState(receiver,[0,0,0],[1,0,0,0])
        for i in range(3):
            sat=SatelliteState('fixture','SYNTHETIC',r[i],v[i],app.F0,0,'fixture',t[i],'SYNTHETIC')
            result=DopplerModel([sat],timestamp_s=t[i],lever_arm_b_m=[0,0,0]).predict(state)
            np.testing.assert_allclose(y[i],result.value[0],rtol=1e-13,atol=1e-9)
            np.testing.assert_allclose(h[i],result.jacobian[0,:3],rtol=1e-12,atol=1e-15)

    def test_variable_projection_never_fits_holdout(self):
        t=np.linspace(60,290,35);train=np.arange(35)<23;m=analytic_model();p=np.array([25.,30.,0.,10.])
        y=m.predict(t,p)[0]+7+.2*(t-np.mean(t[train]))
        a=app.Fit(m,t,y,train);changed=y.copy();changed[~train]+=100000
        b=app.Fit(m,t,changed,train)
        np.testing.assert_allclose(a.residual(p),b.residual(p),atol=1e-12)
        np.testing.assert_allclose(a.jacobian(p),b.jacobian(p),atol=1e-12)
        total,offset,drift=a.linear_fit(m.predict(t,p)[0])
        self.assertAlmostEqual(offset,7,places=8);self.assertAlmostEqual(drift,.2,places=10)

    def test_projected_jacobian_matches_finite_difference(self):
        t=np.linspace(60,290,35);m=analytic_model();p=np.array([25.,30.,.2,10.]);train=np.arange(35)<23
        fit=app.Fit(m,t,m.predict(t,p)[0],train)
        j=fit.jacobian(p)
        for i,eps in enumerate([1e-4,1e-4,1e-4,1e-3]):
            delta=np.eye(4)[i]*eps
            difference=(fit.residual(p+delta)-fit.residual(p-delta))/(2*eps)
            np.testing.assert_allclose(j[:,i],difference,rtol=2e-4,atol=2e-6)

    def test_seeds_are_global_and_reference_free(self):
        seeds=np.array(list(app.global_seeds(48)))
        self.assertEqual(seeds.shape,(144,4));self.assertGreater(np.ptp(seeds[:,0]),150)
        self.assertGreater(np.ptp(seeds[:,1]),340);self.assertEqual(set(seeds[:,3]),{-50,0,50})

    def test_receiver_transmitter_offset_exact_null(self):
        from honeywell_nav.doppler import SatelliteState,DopplerModel
        from honeywell_nav.state import OscillatorState
        m=analytic_model();t=np.array([100.]);_,_,r,v,receiver=m.predict(t,[25,30,0,0])
        state=OscillatorState(receiver,[0,0,0],[1,0,0,0])
        sat=SatelliteState('fixture','SYNTHETIC',r[0],v[0],app.F0,0,'fixture',100,'SYNTHETIC')
        dm=DopplerModel([sat],timestamp_s=100,lever_arm_b_m=[0,0,0])
        self.assertEqual(dm.predict(state).jacobian[0,15]+dm.transmitter_jacobian(['fixture'])[0,0],0)

    def test_candidate_selection_ignores_holdout_and_truth(self):
        a=dict(success=True,minimum_train_elevation_deg=1,train_rms_hz=1,heldout_rms_hz=1000)
        b=dict(success=True,minimum_train_elevation_deg=1,train_rms_hz=2,heldout_rms_hz=0)
        c=dict(success=True,minimum_train_elevation_deg=-1,train_rms_hz=0,heldout_rms_hz=0)
        self.assertIs(app.choose([a,b,c]),a)

    def test_reference_loaded_only_after_frozen_blind_result(self):
        import inspect
        source=inspect.getsource(app.run)
        self.assertLess(source.index("save(out/'blind_results.json'"),source.index('evaluation=evaluate_reference('))
        for fn in (app.global_seeds,app.multistart,app.choose,app.Fit):
            self.assertNotIn('reference_path',inspect.getsource(fn))


if __name__=='__main__':unittest.main()
