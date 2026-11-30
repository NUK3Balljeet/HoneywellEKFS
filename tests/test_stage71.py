"""Independent consistency, coarse Jacobian/noise/handoff and shared-frame checks."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
import numpy as np
from numpy.testing import assert_allclose
from scipy.integrate import quad
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from honeywell_nav.orbits.tle import load_tles
from honeywell_nav.orbits.propagation import OrbitPropagator,StaleTleError,Sgp4PropagationError
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch,EarthOrientationUnavailable,LeapSecondPolicyError
from honeywell_nav.coarse_initialization import clock_covariance,BatchData,CoarseProblem
from honeywell_nav.simulation.config import Parameters,profile_values
from honeywell_nav.simulation.truth import trajectory_inputs,synthetic_world,ORIGIN,NED
from honeywell_nav.simulation.coarse_cases import batch_inputs,gyro_pose_at,make_handoff
from honeywell_nav.simulation.consistency import decompose,nees,nonlinear_force_moments
from honeywell_nav.measurement_update import right_jacobian
from honeywell_nav.simulation.experiment import run
from analyze_stage71_consistency import geometry
from evaluate_stage71_initialization import initial_pose

DATA=ROOT/'tests/data/orbits';EPOCH=UtcEpoch('2026-11-14T12:00:00Z')


class SharedOrbitTests(unittest.TestCase):
    def setUp(self):
        self.frames=ArchivedTimeFrames(DATA/'finals2000A.all',DATA/'Leap_Second.dat',allow_predictive_eop=True,provenance='offline regression fixture')
        self.records=[load_tles(DATA/'iridium_next.tle',source='archive')[0],load_tles(DATA/'orbcomm.tle',source='archive')[0]]

    def test_vector_frame_equals_scalar_position_and_velocity(self):
        service=OrbitPropagator(self.frames,maximum_tle_age_days=3,cache_size=0)
        a=service.propagate_many(self.records,EPOCH);b=service.propagate_many_shared(self.records,EPOCH)
        for x,y in zip(a,b):
            assert_allclose(x.position_e_m,y.position_e_m,atol=1e-8,rtol=0)
            assert_allclose(x.velocity_e_mps,y.velocity_e_mps,atol=2e-7,rtol=0)
            self.assertEqual(x.eop_diagnostics,y.eop_diagnostics)
            self.assertEqual(x.tle_age_days,y.tle_age_days)

    def test_shared_cache_hits_recheck_policy_and_missing_EOP(self):
        service=OrbitPropagator(self.frames,maximum_tle_age_days=3)
        first=service.propagate_many_shared(self.records,EPOCH);second=service.propagate_many_shared(self.records,EPOCH)
        self.assertIs(first[0],second[0]);self.assertEqual(service.cache_hits,2)
        self.frames.allow_predictions=False
        with self.assertRaises(EarthOrientationUnavailable):service.propagate_many_shared(self.records,EPOCH)
        self.frames.allow_predictions=True;self.frames._table=self.frames._table[:10].copy()
        with self.assertRaises(EarthOrientationUnavailable):service.propagate_many_shared(self.records,EPOCH)

    def test_age_future_leap_and_duplicate_checks_unchanged(self):
        service=OrbitPropagator(self.frames,maximum_tle_age_days=3)
        for epoch in [UtcEpoch('2026-10-30T23:59:00Z'),UtcEpoch('2026-11-20T12:00:00Z')]:
            with self.assertRaises(StaleTleError):service.propagate_many_shared(self.records,epoch)
        with self.assertRaises(LeapSecondPolicyError):service.propagate_many_shared(self.records,UtcEpoch('2016-12-31T23:59:60Z'))
        with self.assertRaises(LeapSecondPolicyError):service.propagate_many_shared(self.records,UtcEpoch('2028-01-01T00:00:00Z'))
        with self.assertRaises(ValueError):service.propagate_many_shared(self.records*2,EPOCH)
        with self.assertRaises(ValueError):self.frames.transform_many([[1,2,3]],[[float('nan'),0,0]],EPOCH)

    def test_shared_velocity_position_finite_difference(self):
        service=OrbitPropagator(self.frames,maximum_tle_age_days=3)
        zero=service.propagate_many_shared(self.records,EPOCH)
        plus=service.propagate_many_shared(self.records,self.frames.shift_utc(EPOCH,.1))
        minus=service.propagate_many_shared(self.records,self.frames.shift_utc(EPOCH,-.1))
        for a,b,c in zip(zero,plus,minus):assert_allclose((b.position_e_m-c.position_e_m)/.2,a.velocity_e_mps,atol=.03,rtol=0)


class ConsistencyTests(unittest.TestCase):
    def test_schmidt_external_correction_full_joint_MC(self):
        from honeywell_nav.sensor_measurements.barometric import BarometerTracker
        from test_sensor_measurements import baro_model
        rng=np.random.default_rng(7103);a=rng.normal(size=(19,19));joint=a@a.T/19+np.eye(19)
        tracker=BarometerTracker(baro_model(),joint[:17,:17],timestamp_s=0)
        tracker.cross=joint[:17,17:].copy();tracker.nuisance=joint[17:,17:].copy()
        samples=rng.multivariate_normal(np.zeros(19),joint,size=100000)
        for _ in range(20):
            h=rng.normal(size=(2,17));r=np.diag([.7,1.3]);p=tracker.p
            s=h@p@h.T+r;k=np.linalg.solve(s,(p@h.T).T).T
            reset=np.eye(17);reset[6:9,6:9]=right_jacobian(np.array([.02,-.01,.03]))
            change=reset@(np.eye(17)-k@h)
            updated=change@p@change.T+reset@k@r@k.T@reset.T
            result=SimpleNamespace(accepted=True,covariance=updated,gain=k,reset=reset,innovation_covariance=s)
            tracker.transport_navigation_correction(result,h,r)
            noise=rng.multivariate_normal(np.zeros(2),r,size=len(samples))
            samples[:,:17]=samples[:,:17]@change.T-noise@(reset@k).T
        predicted=np.block([[tracker.p,tracker.cross],[tracker.cross.T,tracker.nuisance]])
        scale=np.sqrt(np.diag(predicted));defect=(np.cov(samples,rowvar=False)-predicted)/scale[:,None]/scale[None,:]
        self.assertLess(np.max(np.abs(defect)),.035)

    def test_conditional_NEES_allocations_sum_with_correlations(self):
        rng=np.random.default_rng(7101);a=rng.normal(size=(15,15));p=a@a.T+np.eye(15)
        e=rng.normal(size=15);s=decompose(e,p)
        self.assertAlmostEqual(s['sum_allocations'],nees(e,p),places=10)
        self.assertTrue(all(v>=-1e-10 for v in s['additive_Shapley_conditional_allocations'].values()))
        self.assertGreater(abs(sum(s['marginal_nees'].values())-s['joint_nees15']),.01)

    def test_quaternion_reset_covariance_independent_MC(self):
        rng=np.random.default_rng(7102);correction=np.array([.12,-.08,.15]);cov=np.diag([.002,.003,.004])**2
        errors=rng.multivariate_normal(np.zeros(3),cov,size=50000)
        transformed=(Rotation.from_rotvec(-correction)*Rotation.from_rotvec(correction+errors)).as_rotvec()
        jac=right_jacobian(correction);expected=jac@cov@jac.T
        scale=np.sqrt(np.diag(expected));defect=(np.cov(transformed,rowvar=False)-expected)/scale[:,None]/scale[None,:]
        self.assertLess(np.max(np.abs(defect)),.035)

    def test_nonlinear_rotated_force_has_omitted_second_order_mean(self):
        force=np.array([0,0,-9.8]);r=np.eye(3)
        broad=nonlinear_force_moments(force,r,np.diag(np.deg2rad([5,5,20])**2),samples=20000)
        small=nonlinear_force_moments(force,r,np.diag(np.deg2rad([.5,.5,2])**2),samples=20000)
        self.assertGreater(abs(broad['actual_mean_mps2'][2]),.05)
        self.assertLess(abs(broad['linear_mean_mps2'][2]),1e-12)
        self.assertGreater(broad['nonlinear_remainder_rms_mps2'][2],30*small['nonlinear_remainder_rms_mps2'][2])

    def test_clock_temporal_covariance_matches_independent_quadrature(self):
        t=[0,.1,1,2];s=[.2,.9,2.1];actual=clock_covariance(t,s,.3,.2)
        expected=np.array([[.3*min(a,b)+.2*quad(lambda u:(a-u)*(b-u),0,min(a,b))[0] for b in s] for a in t])
        assert_allclose(actual,expected,atol=1e-14)


class CoarseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=Parameters(duration_s=40);cls.g=geometry(40);cls.ins=trajectory_inputs(cls.p,'moving',cls.g)
        cls.world=synthetic_world(cls.p,cls.ins,cls.g,seed=7007,profile='baseline')
        cls.position=ORIGIN+NED@np.array([12000,16000,0]);cls.velocity=cls.ins.velocity[0]+NED@np.array([.2,-.1,-.1])

    def problem(self,world=None):return batch_inputs(self.p,self.g,self.world if world is None else world,self.position,self.velocity)

    def test_all_scaled_batch_Jacobians_against_central_differences(self):
        problem=self.problem();z=np.linspace(-.1,.1,problem.n);analytic=problem.jacobian(z);columns=[]
        # Step convergence at 1e-2 and 1e-3 passes the same tolerance. Smaller
        # steps lose precision subtracting ECEF heights near 6e6 metres.
        for i in range(problem.n):
            delta=np.eye(problem.n)[i]*1e-3;columns.append((problem.residual(z+delta)-problem.residual(z-delta))/(2e-3))
        actual=np.column_stack(columns)
        assert_allclose(actual,analytic,atol=2e-5,rtol=2e-5)

    def test_common_receiver_transmitter_frequency_gauge_is_not_data_observable(self):
        problem=self.problem();x=problem.mean.copy()
        _,h=problem.model(x,problem.rf_train,problem.h_train)
        gauge=np.zeros(problem.n);gauge[problem.clock]=1;gauge[problem.tx:]=1
        assert_allclose(h@gauge,0,atol=1e-6,rtol=0)
        # The Gaussian prior anchors the gauge; measurements cannot identify it.
        self.assertGreater(np.linalg.norm(np.linalg.solve(problem.root,gauge)),0)

    def test_twenty_km_multistart_withheld_gate_and_dense_nuisance_covariance(self):
        problem=self.problem();solution=problem.solve(multistart=True)
        self.assertTrue(solution['accepted']);self.assertEqual(len(solution['trials']),9)
        self.assertLess(solution['horizontal_95_major_m'],500)
        self.assertLess(solution['withheld_nis'],solution['withheld_threshold'])
        covariance=solution['covariance'];self.assertGreater(np.linalg.norm(covariance[:6,6:]),0)
        self.assertTrue(np.all(np.isfinite(covariance)))
        # No fixed accuracy or global-convergence assertion is used for acceptance.
        self.assertNotIn('truth',vars(problem))

    def test_bad_geometry_uncertainty_is_not_forced_to_initialize(self):
        world=synthetic_world(self.p,self.ins,self.g,seed=7007,profile='poor_geometry')
        solution=self.problem(world).solve(multistart=True)
        self.assertFalse(solution['accepted'])
        self.assertIn(solution['reason'],['horizontal_uncertainty_exceeds_500m','withheld_innovation_rejected','ambiguous_modes'])

    def test_uncertain_transmitters_prevent_false_precise_handoff(self):
        world=synthetic_world(self.p,self.ins,self.g,seed=7007,profile='transmitter_uncertainty')
        solution=self.problem(world).solve(multistart=True)
        self.assertFalse(solution['accepted'])
        self.assertGreater(solution['horizontal_95_major_m'],1000)

    def test_wrong_withheld_carrier_shifts_rejected(self):
        problem=self.problem();data=problem.data;values=data.frequencies_hz.copy()
        values[data.times_s>30]+=1000
        bad=replace(data,frequencies_hz=values)
        solution=CoarseProblem(bad,problem.prior,training_end_s=30,validation_end_s=35).solve(multistart=False)
        self.assertFalse(solution['accepted']);self.assertEqual(solution['reason'],'withheld_innovation_rejected')

    def test_handoff_retains_clock_pressure_transmitter_correlations_and_skips_consumed_epochs(self):
        solution=self.problem().solve(multistart=False)
        pose,cov=initial_pose(self.p,self.ins,self.position,self.velocity,profile_values(self.p,'baseline'))
        pose,cov=gyro_pose_at(self.p,self.world,pose,cov,35)
        h=make_handoff(solution,pose,cov)
        self.assertGreater(np.linalg.norm(h['joint_covariance'][17:19,19:]),0)
        r=run(self.p,self.g,self.world,configuration='full',initial_horizontal_error_m=20000,handoff=h,diagnostics=True)
        self.assertIsNone(r['summary']['failure']);self.assertEqual(r['history'][0]['time_s'],35)
        self.assertTrue(all(x['time_s']>35 for x in r['innovations']))

    def test_invalid_metadata_and_no_rf_never_silently_fall_back(self):
        problem=self.problem()
        with self.assertRaises(ValueError):replace(problem.data,provenance='')
        with self.assertRaises(ValueError):replace(problem.prior,oscillator_sigma=float('nan'))
        with self.assertRaises(ValueError):CoarseProblem(replace(problem.data,available=np.zeros_like(problem.data.available)),problem.prior,training_end_s=30,validation_end_s=35)
        with self.assertRaises(ValueError):CoarseProblem(problem.data,problem.prior,training_end_s=35,validation_end_s=30)


if __name__=='__main__':unittest.main()
