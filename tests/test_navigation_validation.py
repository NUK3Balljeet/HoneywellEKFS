"""Synthetic integration regressions: physics, provenance and orchestration."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
import json
import numpy as np
from numpy.testing import assert_allclose

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from honeywell_nav.simulation.config import Parameters
from honeywell_nav.simulation.orbits import prepare_geometry
from honeywell_nav.simulation.truth import (trajectory,ideal_imu,trajectory_inputs,synthetic_world,
    ORIGIN,NED,OMEGA,MU)
from honeywell_nav.simulation.experiment import run

ROOT=Path(__file__).resolve().parents[1]


class TruthTests(unittest.TestCase):
    def test_analytic_trajectory_position_velocity_acceleration(self):
        eps=.001;t=np.array([0.,20.,80.])
        for kind in ['stationary','moving']:
            r,v,a,rotation,f=trajectory(t,kind)
            rp,vp,*_=trajectory(t+eps,kind);rm,vm,*_=trajectory(t-eps,kind)
            assert_allclose((rp-rm)/(2*eps),v,atol=1e-6,rtol=0)
            assert_allclose((vp-vm)/(2*eps),a,atol=1e-8,rtol=0)
            assert_allclose(rotation.transpose(0,2,1)@rotation,np.broadcast_to(np.eye(3),(len(t),3,3)),atol=1e-12)
            assert_allclose(np.linalg.det(rotation),1,atol=1e-12)

    def test_independent_IMU_reconstructs_ECEF_acceleration_and_rotation(self):
        t=np.array([0.,10.,100.]);eps=.001
        for kind in ['stationary','moving']:
            r,v,a,rotation,f=trajectory(t,kind);accel,gyro=ideal_imu(t,kind)
            gravity=-MU*r/np.linalg.norm(r,axis=1)[:,None]**3-np.cross(OMEGA,np.cross(OMEGA,r))
            reconstructed=np.einsum('nij,nj->ni',rotation,accel)+gravity-2*np.cross(OMEGA,v)
            assert_allclose(reconstructed,a,atol=1e-12)
            relative=gyro-np.einsum('nji,j->ni',rotation,OMEGA)
            rm=trajectory(t-eps,kind)[3];rp=trajectory(t+eps,kind)[3]
            derivative=(rp-rm)/(2*eps)
            # R_dot column j = R (omega x basis_j).
            skew=np.array([[[0,-w[2],w[1]],[w[2],0,-w[0]],[-w[1],w[0],0]] for w in relative])
            assert_allclose(derivative,rotation@skew,atol=2e-7)

    def test_parameter_validation(self):
        for changes in [dict(dt_s=0),dict(duration_s=float('nan')),dict(magnetic_hz=3),dict(gate_probability=1.1)]:
            with self.assertRaises(ValueError):replace(Parameters(),**changes)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=Parameters(duration_s=2)
        cls.geometry=prepare_geometry(cls.p,ROOT/'tests/data/orbits')
        cls.inputs=trajectory_inputs(cls.p,'moving',cls.geometry)
        cls.world=synthetic_world(cls.p,cls.inputs,cls.geometry,seed=7007,profile='baseline')

    def test_actual_archived_orbit_families_and_explicit_synthetic_RF(self):
        self.assertEqual(self.geometry['epoch_utc'],'2026-11-14T12:00:00Z')
        self.assertIn('ORBCOMM',self.geometry['constellations'])
        self.assertIn('Iridium',self.geometry['constellations'])
        self.assertIn('PERFECT SYNTHETIC',self.geometry['scope'])
        self.assertEqual(len(self.geometry['poor_pair_indices']),2)
        self.assertTrue(all(len(x)==64 for x in self.geometry['tle_sha256']))

    def test_seed_reproducible_and_world_inputs_immutable_to_filter(self):
        other=synthetic_world(self.p,self.inputs,self.geometry,seed=7007,profile='baseline')
        for key in ['imu_a','imu_g','y','d','pressure','mag','tx','rf','present']:
            assert_allclose(self.world[key],other[key],atol=0,rtol=0)
        before=self.world['rf'].copy();run(self.p,self.geometry,self.world,configuration='full',initial_horizontal_error_m=500)
        assert_allclose(before,self.world['rf'],atol=0,rtol=0)

    def test_all_three_configurations_and_Schmidt_paths(self):
        for config in ['imu','mag_baro','full']:
            result=run(self.p,self.geometry,self.world,configuration=config,initial_horizontal_error_m=500)
            json.dumps(result,allow_nan=False)  # Report is usable, not just numerical arrays.
            s=result['summary'];self.assertIsNone(s['failure']);self.assertEqual(s['duration_completed_s'],2)
            self.assertTrue(s['all_measurements_synthetic']);self.assertFalse(s['physical_acquisition_latency_measured'])
            self.assertAlmostEqual(result['history'][0]['horizontal_error_m'],500,delta=1e-6)
            if config=='imu':self.assertEqual(len(result['innovations']),0)
            else:
                self.assertGreater(s['counts']['pressure:accepted'],0)
                self.assertGreater(s['counts']['magnetic:accepted'],0)
            if config=='full':
                self.assertGreater(s['counts']['doppler:accepted'],0)
                self.assertEqual(s['observability']['dimension'],19+len(self.geometry['norad_ids']))

    def test_fixed_position_prior_not_selected_from_true_initial_error(self):
        small=run(self.p,self.geometry,self.world,configuration='full',initial_horizontal_error_m=100)
        large=run(self.p,self.geometry,self.world,configuration='full',initial_horizontal_error_m=20000)
        self.assertEqual(small['summary']['filter_horizontal_prior_sigma_m'],large['summary']['filter_horizontal_prior_sigma_m'])
        self.assertEqual(small['history'][0]['horizontal_95_ellipse_major_m'],large['history'][0]['horizontal_95_ellipse_major_m'])
        self.assertGreater(large['history'][0]['nees_17'],small['history'][0]['nees_17'])

    def test_missing_RF_and_restricted_geometry(self):
        missing=dict(self.world);missing['present']=np.zeros_like(self.world['present'])
        result=run(self.p,self.geometry,missing,configuration='full',initial_horizontal_error_m=500)
        self.assertIsNone(result['summary']['failure']);self.assertEqual(result['summary']['counts']['doppler:missing'],2)
        poor=synthetic_world(self.p,self.inputs,self.geometry,seed=7007,profile='poor_geometry')
        self.assertTrue(np.all(poor['present'].sum(axis=1)<=2))
        result=run(self.p,self.geometry,poor,configuration='full',initial_horizontal_error_m=500)
        self.assertTrue(all(x['velocity_clock_rank']<=2 for x in result['rf_geometry']))

    def test_declared_model_mismatch_and_clock_prior_scenarios(self):
        drift=synthetic_world(self.p,self.inputs,self.geometry,seed=7007,profile='imu_mismatch')
        clock=synthetic_world(self.p,self.inputs,self.geometry,seed=7007,profile='clock_uncertainty')
        self.assertEqual(drift['knobs']['imu_truth_multiplier'],5)
        self.assertGreater(clock['knobs']['clock_sigma'],self.world['knobs']['clock_sigma'])
        self.assertGreater(np.linalg.norm(drift['ba'][0]),np.linalg.norm(self.world['ba'][0]))


if __name__=='__main__':unittest.main()
