"""Stage 7.2 acquisition physics, identifiability and full covariance tests."""
from pathlib import Path
import sys
import unittest
from dataclasses import replace
import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from evaluate_stage72_initialization import fixture, POLICY, error
from honeywell_nav.attitude_initialization import AttitudeInitializer, StaticWindow, calibrate_accelerometer, apply_to_handoff
from honeywell_nav.measurement_update import correct
from honeywell_nav.oscillator import lift_prediction
from honeywell_nav.quaternion import rotation_matrix
from scipy.linalg import block_diag


class AcquisitionTests(unittest.TestCase):
    def run_case(self, scenario='small', **kwargs):
        s,p,w,model,m,truth,rng=fixture(720031,scenario)
        return AttitudeInitializer(POLICY).initialize(s,p,w,model,m,**kwargs),truth

    def test_large_attitude_acquired_without_initial_quaternion_dependency(self):
        result,t=self.run_case('large')
        self.assertTrue(result['accepted']);self.assertLess(np.linalg.norm(error(result['state'],t)[6:9]),.1)
        self.assertEqual(len(result['hypotheses']),3)

    def test_single_and_multiple_starts_agree_in_good_geometry(self):
        a,_=self.run_case('large');b,_=self.run_case('large',multistart=False)
        assert_allclose(a['state'].as_vector(),b['state'].as_vector(),atol=1e-6)
        assert_allclose(a['joint_covariance'],b['joint_covariance'],atol=1e-7)

    def test_earth_rotation_subtracted_from_gyro_bias(self):
        s,p,w,model,m,t,_=fixture()
        rot=t['rotation'];f=rot.T@(-AttitudeInitializer(POLICY).earth.effective_gravity(t['r']))
        # Make all vector means noiseless, including zero prior accel bias.
        s=replace(s,position_e=t['r'],accel_bias_b=t['ba'])
        w=replace(w,accelerometer_mps2=np.tile(f+t['ba'],(21,1)),
                  gyroscope_radps=np.tile(rot.T@np.array([0,0,7.292115e-5])+t['bg'],(21,1)))
        m=replace(m,value=t['mag'])
        p[12:15,12:15]=np.eye(3)*.1**2
        r=AttitudeInitializer(POLICY).initialize(s,p,w,model,m)
        self.assertTrue(r['accepted']);assert_allclose(r['state'].gyro_bias_b,t['bg'],atol=1e-8)

    def test_single_pose_keeps_bias_tilt_coupling(self):
        r,_=self.run_case()
        c=r['joint_covariance'];self.assertGreater(np.linalg.norm(c[6:9,9:12]),1e-6)
        self.assertGreater(np.linalg.eigvalsh(c[9:12,9:12])[-1],.0005)

    def test_gravity_only_retains_unresolved_heading(self):
        s,p,w,model,m,t,_=fixture()
        r=AttitudeInitializer(POLICY).initialize(s,p,w,model,None)
        self.assertFalse(r['accepted']);self.assertEqual(r['reason'],'heading_unresolved')
        self.assertEqual(r['gravity_roll_pitch_rad'].shape,(2,))
        self.assertNotIn('state',r)

    def test_no_independent_rest_evidence_refuses_handoff(self):
        r,_=self.run_case('unconfirmed_rest');self.assertEqual(r['reason'],'rest_not_independently_confirmed')

    def test_moving_window_rejected(self):
        r,_=self.run_case('moving');self.assertEqual(r['reason'],'nonstationary_variation')

    def test_short_window_rejected(self):
        s,p,w,model,m,t,_=fixture();w=replace(w,times_s=np.linspace(-.5,0,21))
        r=AttitudeInitializer(POLICY).initialize(s,p,w,model,m)
        self.assertEqual(r['reason'],'insufficient_static_duration')

    def test_invalid_magnetic_and_poor_geometry_rejected(self):
        for case in ['norm_interference','flagged_interference','poor_geometry']:
            r,_=self.run_case(case);self.assertFalse(r['accepted'])

    def test_explicit_invalid_calibration_rejected(self):
        r,_=self.run_case(calibration_valid=False)
        self.assertEqual(r['reason'],'invalid_magnetic_calibration')

    def test_covariance_matches_independent_local_finite_difference_information(self):
        s,p,w,model,m,t,_=fixture()
        result=AttitudeInitializer(POLICY).initialize(s,p,w,model,m)
        s=result['state'];rotation=rotation_matrix(s.quaternion_eb)
        scale=np.r_[[30.]*3,[.5]*3,[.1]*3,[.03]*3,[.0003]*3,2e-7,1e-9]
        def measurement(dx):
            r=rotation@Rotation.from_rotvec(dx[6:9]).as_matrix()
            # Independent central gravity expression, not production Jacobian.
            pos=s.position_e+dx[:3];omega=np.array([0,0,7.292115e-5])
            g=-3.986004418e14*pos/np.linalg.norm(pos)**3-np.cross(omega,np.cross(omega,pos))
            return np.r_[r.T@(-g)+s.accel_bias_b+dx[9:12],
                r.T@omega+s.gyro_bias_b+dx[12:15],r.T@model.reference.field_e_t]
        h=[]
        for k in range(17):
            step=np.eye(17)[k]*scale[k]*1e-4
            h.append((measurement(step)-measurement(-step))/(2e-4))
        h=np.array(h).T
        _,noise,_,_=w.statistics();r=block_diag(noise,m.covariance)
        keep=np.r_[0:6,9:17];info=np.zeros((17,17))
        info[np.ix_(keep,keep)]=np.linalg.inv(p[np.ix_(keep,keep)]/scale[keep,None]/scale[None,keep])
        expected=np.linalg.inv(info+h.T@np.linalg.solve(r,h))
        actual=result['joint_covariance']/scale[:,None]/scale[None,:]
        assert_allclose(actual,expected,atol=3e-7,rtol=3e-5)

    def test_norm_preserving_mounting_is_not_claimed_detectable(self):
        r,t=self.run_case('wrong_mounting')
        self.assertTrue(r['accepted']);self.assertGreater(np.linalg.norm(error(r['state'],t)[6:9]),.25)

    def test_invalid_covariance_ids_units_times_and_prior_reuse(self):
        s,p,w,model,m,t,_=fixture()
        for changes in [dict(times_s=np.zeros(21)),dict(acquisition_ids=('same',)*21),
                        dict(accelerometer_mps2=np.full((21,3),np.nan)),dict(covariance=np.eye(126)*-1)]:
            with self.assertRaises(ValueError):replace(w,**changes)
        with self.assertRaises(ValueError):AttitudeInitializer(POLICY).initialize(s,p,w,model,replace(m,units=('uT',)*3))
        with self.assertRaises(ValueError):AttitudeInitializer(POLICY).initialize(s,p,w,model,m,prior_observation_ids={w.acquisition_ids[0]})

    def test_prior_attitude_cross_correlations_cannot_be_silently_erased(self):
        s,p,w,model,m,t,_=fixture();p[6,9]=p[9,6]=1e-5
        with self.assertRaises(ValueError):AttitudeInitializer(POLICY).initialize(s,p,w,model,m)

    def test_correlated_sample_noise_does_not_average_away(self):
        s,p,w,model,m,t,_=fixture();mean,c,_,_=w.statistics()
        common=np.diag([.01**2]*3+[1e-5**2]*3)
        wc=replace(w,covariance=w.covariance+np.kron(np.ones((21,21)),common))
        _,cc,_,_=wc.statistics();assert_allclose(cc,c+common,atol=1e-17)

    def test_declination_mounting_transform_invariance(self):
        s,p,w,model,m,t,_=fixture()
        mount=Rotation.from_euler('xyz',[12,-7,21],degrees=True).as_matrix()
        calibration=replace(model.calibration,sensor_to_body=mount)
        z,c=calibration.calibrate(mount.T@m.value,mount.T@m.covariance@mount)
        assert_allclose(z,m.value,atol=1e-18);assert_allclose(c,m.covariance,atol=1e-25)
        a=AttitudeInitializer(POLICY).initialize(s,p,w,model,m)
        b=AttitudeInitializer(POLICY).initialize(s,p,w,replace(model,calibration=calibration),replace(m,value=z,covariance=c))
        assert_allclose(a['state'].as_vector(),b['state'].as_vector(),atol=1e-7)

    def test_full_clock_and_nuisance_cross_correlations_survive_handoff(self):
        s,p,w,model,m,t,_=fixture()
        sigma=np.r_[np.sqrt(np.diag(p)),10,1,2e-10]
        joint=np.diag(sigma**2)
        for i,j in [(0,15),(9,17),(12,19),(15,18)]:joint[i,j]=joint[j,i]=.2*sigma[i]*sigma[j]
        r=AttitudeInitializer(POLICY).initialize(s,joint,w,model,m)
        self.assertTrue(r['accepted']);self.assertGreater(abs(r['joint_covariance'][6,17]),0)
        h=dict(state=s,joint_covariance=joint,time_s=0,reference_pressure_pa=100000.,barometric_bias_mean_m=0.,transmitter_means=np.zeros(1))
        output=apply_to_handoff(h,r)
        assert_allclose(output['joint_covariance'],r['joint_covariance'])
        self.assertEqual(output['consumed_observation_ids'],r['consumed_observation_ids'])
        duplicate=correct(output['state'],output['joint_covariance'][:17,:17],m,
            lambda x:lift_prediction(model.predict(x,0)),state_time_s=0,seen_observation_ids=output['consumed_observation_ids'])
        self.assertEqual(duplicate.reason,'duplicate')
        with self.assertRaises(ValueError):apply_to_handoff(dict(h,time_s=1),r)

    def test_handoff_refuses_ambiguous_result(self):
        r,_=self.run_case('poor_geometry')
        with self.assertRaises(ValueError):apply_to_handoff({},r)


class CalibrationTests(unittest.TestCase):
    def test_multi_pose_additive_bias_recovered(self):
        rng=np.random.default_rng(7250);directions=rng.normal(size=(24,3));directions/=np.linalg.norm(directions,axis=1)[:,None]
        bias=np.array([.08,-.04,.03]);a=9.8*directions+bias+rng.normal(size=(24,3))*.002
        r=calibrate_accelerometer(a,np.eye(a.size)*.002**2,9.8,provenance='synthetic diverse poses')
        self.assertTrue(r['accepted']);assert_allclose(r['bias_b_mps2'],bias,atol=.003)

    def test_single_pose_bias_is_not_identifiable(self):
        with self.assertRaises(ValueError):calibrate_accelerometer([[0,0,9.8]],np.eye(3),9.8,provenance='single pose')

    def test_repeated_poses_cannot_calibrate_all_axes(self):
        with self.assertRaises(ValueError):calibrate_accelerometer(np.tile([0,0,9.8],(6,1)),np.eye(18)*.001,9.8,provenance='repeated pose')


if __name__=='__main__':unittest.main()
