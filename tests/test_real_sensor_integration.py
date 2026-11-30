"""Stage 8: real-file refusals and independent synthetic protocol fixtures.

Fixtures exercise software only. They are never presented as hardware data.
"""
import csv
from dataclasses import replace,asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from honeywell_nav.recorded_sensors import (load_csv,adapt,SensorContract,UnverifiedRecording,integer,convert,sha256,LEGACY)
from honeywell_nav.sensor_replay import ReplaySeed,replay,initialize_static
from honeywell_nav.frames import geodetic_to_ecef,ned_to_ecef
from honeywell_nav.attitude_initialization import AttitudeInitializer,InitializationPolicy
from honeywell_nav.state import OscillatorState
from honeywell_nav.sensor_measurements.magnetic import MagnetometerModel,MagneticCalibration,MagneticChecks,LocalMagneticReference
from honeywell_nav.oscillator import FrequencyNoise
from honeywell_nav.process_noise import ProcessNoise,NoiseDensity
from replay_real_sensors import run_recording,plot_replay
from audit_real_sensors import assess


def fixture(directory,n=60,asynchronous=False):
    """Analytic static specific force and Earth rate; no production INS truth."""
    directory=Path(directory);path=directory/'SYNTHETIC_PROTOCOL_FIXTURE.csv'
    lat,lon=np.deg2rad([45,-93]);origin=geodetic_to_ecef(lat,lon,250);ned=ned_to_ecef(lat,lon)
    rot=ned@Rotation.from_euler('xyz',[8,-5,20],degrees=True).as_matrix();q=Rotation.from_matrix(rot).as_quat()
    omega=np.array([0,0,7.292115e-5]);g=-3.986004418e14*origin/np.linalg.norm(origin)**3-np.cross(omega,np.cross(omega,origin))
    force=rot.T@(-g);rate=rot.T@omega;field=ned@np.array([20,2,45])*1e-6
    rng=np.random.default_rng(8000);rows=[]
    for i in range(n):
        a=force+rng.normal(size=3)*.001;gyro=np.rad2deg(rate+rng.normal(size=3)*1e-6)
        mag=(rot.T@field+rng.normal(size=3)*.01e-6)*1e6
        row=dict(imu_id=i,imu_start_us=i*40000,imu_end_us=(i+1)*40000,
            ax=a[0],ay=a[1],az=a[2],gx=gyro[0],gy=gyro[1],gz=gyro[2],
            mag_id=i,mag_us=(i+1)*40000-(20000 if asynchronous else 0),mx=mag[0],my=mag[1],mz=mag[2],
            pressure_id=i,pressure_us=(i+1)*40000,pressure_hpa=1000+rng.normal()*.0005,
            cal_sys=3,cal_gyro=3,cal_accel=3,cal_mag=3,sys_error=0)
        rows.append(row)
    def write():
        with path.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    write()
    contract=SensorContract(sha256(path),'synthetic-boot','SYNTHETIC protocol fixture, not firmware verification',
        'SYNTHETIC shared clock, exact acquisition timestamps','us','imu_id','imu_start_us','imu_end_us',
        ('ax','ay','az'),('gx','gy','gz'),'m/s^2','deg/s','raw_specific_force',np.eye(3),
        'SYNTHETIC identity mounting','SYNTHETIC conversion counters','SYNTHETIC interval averages',
        'SYNTHETIC exact scale/axes; zero residual bias prior',
        (('cal_sys',3),('cal_gyro',3),('cal_accel',3),('cal_mag',3),('sys_error',0)),.1,
        ('mag_id','mag_us','mx','my','mz','uT','SYNTHETIC independent conversions'),
        ('pressure_id','pressure_us','pressure_hpa','hPa','SYNTHETIC compensated fresh pressure'))
    sigma=np.r_[[10]*3,[.2]*3,[.05]*3,[.02]*3,[1e-4]*3,1e-7,1e-9,2,.5]
    joint=np.diag(sigma**2);joint[2,17]=joint[17,2]=.1*sigma[2]*sigma[17]
    initial=np.r_[origin,np.zeros(3),q[3],q[:3],np.zeros(6),0,0]
    config=dict(dataset_sha256=sha256(path),scenario_kind='synthetic_test_fixture',noise_evidence='SYNTHETIC declared noise, never inferred from real CSV',
        max_step_s=.04,noise=dict(accelerometer=dict(value=.005,unit='m/s^2/sqrt(Hz)'),gyroscope=dict(value=1e-5,unit='rad/s/sqrt(Hz)'),
            accel_bias_rw=dict(value=1e-5,unit='m/s^2/sqrt(s)'),gyro_bias_rw=dict(value=1e-7,unit='rad/s/sqrt(s)')),
        clock_diffusion=dict(offset_rw_per_sqrt_s=0.,drift_rw_per_s_per_sqrt_s=0.,offset_unit='1/sqrt(s)',drift_unit='1/s/sqrt(s)'),
        initialization=dict(method='external',state=initial.tolist(),joint_covariance=joint.tolist(),time_s=0.,
            provenance='SYNTHETIC external independent pose, no hardware claim',consumed_ids=[],reference_pressure_pa=100000.,barometric_bias_m=0.),
        magnetic=dict(reference=dict(position_e=origin.tolist(),field_e_t=field.tolist(),gradient_t_per_m=np.zeros((3,3)).tolist(),
                radius_m=1000.,valid_from_s=0.,valid_to_s=10.,provenance='SYNTHETIC exact local field'),
            calibration=dict(sensor_to_body=np.eye(3).tolist(),hard_iron_t=[0,0,0],soft_iron=np.eye(3).tolist(),verification='SYNTHETIC exact calibration'),
            checks=dict(minimum_norm_t=20e-6,maximum_norm_t=80e-6,maximum_norm_error_t=8e-6),covariance_sensor_t2=(np.eye(3)*(.01e-6)**2).tolist()),
        barometric=dict(reference=dict(pressure_pa=100000.,variance_pa2=4.,origin_e=origin.tolist(),up_e=(-ned[:,2]).tolist(),
                datum_height_m=250.,datum_name='SYNTHETIC local tangent plane',radius_m=1000.,provenance='SYNTHETIC independent pressure reference'),
            checks=dict(minimum_pa=50000.,maximum_pa=110000.),variance_pa2=.05**2,bias_rw_m_per_sqrt_s=.001))
    def save():
        c=asdict(contract);c['sensor_to_body']=contract.sensor_to_body.tolist()
        (directory/'contract.json').write_text(json.dumps(c));(directory/'configuration.json').write_text(json.dumps(config))
    save()
    return path,contract,config,rows,write,save


class AdapterTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def fx(self,**kwargs):return fixture(self.tmp.name,**kwargs)

    def test_exact_unit_conversions(self):
        assert_allclose(convert([180,-90,0],'deg/s','rad/s'),[np.pi,-np.pi/2,0])
        assert_allclose(convert([20,2,45],'uT','T'),[20e-6,2e-6,45e-6])
        self.assertEqual(convert(1000,'hPa','Pa'),100000)
        self.assertEqual(convert(40000,'us','s'),.04)
        with self.assertRaises(ValueError):convert(1,'counts','rad/s')

    def test_integer_tokens_never_truncate(self):
        self.assertEqual(integer('123.0'),123)
        for token in ['123.5','nan','inf','bad']:
            with self.assertRaises(ValueError):integer(token)

    def test_units_frames_and_immutable_inputs(self):
        path,c,_,rows,_,_=self.fx(n=5);rec=load_csv(path);a=adapt(rec,c)
        imu=next(e for e in a.events if e.kind=='imu')
        assert_allclose(imu.value.angular_rate_ib_b,np.deg2rad([rows[0][k] for k in ('gx','gy','gz')]))
        self.assertEqual(imu.interval_start_s,0);self.assertAlmostEqual(imu.acquisition.timestamp_s,.04)
        with self.assertRaises(TypeError):rec.rows[0]['ax']='9'
        with self.assertRaises(ValueError):imu.value.specific_force_b[0]=9

    def test_explicit_mounting_rotation(self):
        path,c,_,_,_,_=self.fx(n=5);rec=load_csv(path);a=adapt(rec,c)
        mount=Rotation.from_euler('xyz',[20,-10,30],degrees=True).as_matrix()
        b=adapt(rec,replace(c,sensor_to_body=mount))
        assert_allclose(b.events[0].value.specific_force_b,mount@a.events[0].value.specific_force_b)
        with self.assertRaises(ValueError):replace(c,sensor_to_body=np.diag([1,1,-1]))

    def test_gravity_subtracted_fields_rejected(self):
        _,c,_,_,_,_=self.fx(n=5)
        with self.assertRaises(ValueError):replace(c,accel_definition='linear_acceleration')
        with self.assertRaises(ValueError):replace(c,accel_fields=('linx','liny','linz'))

    def test_hash_binding_and_required_columns(self):
        path,c,_,_,_,_=self.fx(n=5)
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(path),replace(c,dataset_sha256='0'*64))
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(path),replace(c,imu_start='not_recorded'))

    def test_malformed_CSV_and_fractional_status_rejected(self):
        path,c,_,rows,write,_=self.fx(n=5)
        with path.open('a') as stream:stream.write('broken,row\n')
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(path),replace(c,dataset_sha256=sha256(path)))
        rows[1]['cal_accel']='2.5';write()
        with self.assertRaises(ValueError):adapt(load_csv(path),replace(c,dataset_sha256=sha256(path)))

    def test_missing_values_not_replaced_by_zero(self):
        path,c,_,rows,write,_=self.fx(n=5);rows[1]['gx']='';rows[2]['pressure_hpa']='nan';write();c=replace(c,dataset_sha256=sha256(path))
        data=adapt(load_csv(path),c)
        imu=[e for e in data.events if e.kind=='imu'][1];p=[e for e in data.events if e.kind=='pressure'][2]
        self.assertIsNone(imu.value);self.assertIsNone(p.value)
        self.assertFalse(imu.acquisition.valid);self.assertFalse(p.acquisition.valid)

    def test_missing_sensor_counter_is_not_relabelled(self):
        path,c,_,rows,write,_=self.fx(n=5);rows[1]['pressure_id']='';write();c=replace(c,dataset_sha256=sha256(path))
        data=adapt(load_csv(path),c)
        self.assertEqual(sum(e.kind=='pressure' for e in data.events),4)
        self.assertIn((3,'pressure','missing_conversion_id'),data.issues)

    def test_equal_values_with_distinct_conversions_are_allowed(self):
        path,c,_,rows,write,_=self.fx(n=5)
        for row in rows:row['pressure_hpa']=1000
        write();c=replace(c,dataset_sha256=sha256(path));data=adapt(load_csv(path),c)
        self.assertTrue(all(e.acquisition.fresh for e in data.events if e.kind=='pressure'))

    def test_repeated_conversion_not_an_independent_observation(self):
        path,c,_,rows,write,_=self.fx(n=5)
        for key in ('pressure_id','pressure_us','pressure_hpa'):rows[1][key]=rows[0][key]
        write();c=replace(c,dataset_sha256=sha256(path));p=[e for e in adapt(load_csv(path),c).events if e.kind=='pressure']
        self.assertFalse(p[1].acquisition.fresh);self.assertEqual(p[0].acquisition.observation_id,p[1].acquisition.observation_id)

    def test_conflicting_reused_conversion_rejected(self):
        path,c,_,rows,write,_=self.fx(n=5);rows[1]['pressure_id']=rows[0]['pressure_id'];write()
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(path),replace(c,dataset_sha256=sha256(path)))

    def test_reset_wrap_or_fractional_clock_requires_evidence(self):
        for token in ['1','4294960000','80000.5']:
            with tempfile.TemporaryDirectory() as temp:
                path,c,_,rows,write,_=fixture(temp,n=5);rows[2]['imu_end_us']=token;write()
                if token=='4294960000':rows[3]['imu_end_us']=100;write()
                with self.assertRaises(ValueError):adapt(load_csv(path),replace(c,dataset_sha256=sha256(path)))

    def test_calibration_and_health_failure_invalidate_samples(self):
        path,c,_,rows,write,_=self.fx(n=5);rows[1]['cal_accel']=0;rows[2]['sys_error']=1;write()
        data=adapt(load_csv(path),replace(c,dataset_sha256=sha256(path)))
        self.assertEqual(sum(not e.acquisition.valid for e in data.events),6)

    def test_fused_orientation_cannot_be_magnetic_or_pressure_input(self):
        _,c,_,_,_,_=self.fx(n=5)
        with self.assertRaises(ValueError):replace(c,magnetic=('mag_id','mag_us','qw','qx','qy','T','bad fused mapping'))
        with self.assertRaises(ValueError):replace(c,pressure=('pressure_id','pressure_us','relative_alt_m','Pa','bad altitude mapping'))


class ReplayTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def execute(self,path):return run_recording(path,Path(self.tmp.name)/'contract.json',Path(self.tmp.name)/'configuration.json')

    def test_recorded_fixture_replay_exactly_reproducible(self):
        path,*_=fixture(self.tmp.name,n=30);a=self.execute(path);b=self.execute(path)
        self.assertEqual(a['status'],'completed');self.assertEqual(a,b)
        self.assertFalse(a['RF_used']);self.assertFalse(a['absolute_horizontal_accuracy_validated'])
        self.assertEqual(len(a['innovations']),60)

    def test_covariance_symmetry_PSD_and_quaternion_convention(self):
        path,*_=fixture(self.tmp.name,n=40);r=self.execute(path)
        self.assertEqual(r['status'],'completed')
        for h in r['history']:
            p=np.array(h['joint_covariance']);scale=np.sqrt(np.diag(p));s=p/scale[:,None]/scale[None,:]
            assert_allclose(p,p.T,atol=1e-10)
            self.assertGreater(np.linalg.eigvalsh(s)[0],-1e-10)
            self.assertAlmostEqual(np.linalg.norm(h['state'][6:10]),1,places=13)
        self.assertGreater(np.linalg.norm(np.array(r['history'][-1]['joint_covariance'])[:17,17:]),0)

    def test_asynchronous_measurements_use_actual_epochs(self):
        path,*_=fixture(self.tmp.name,n=8,asynchronous=True);r=self.execute(path)
        self.assertEqual(r['status'],'completed');self.assertEqual(r['innovations'][0]['time_s'],.02)
        self.assertEqual(r['innovations'][0]['sensor'],'magnetic');self.assertEqual(r['final_time_s'],.32)

    def test_missing_IMU_interval_stops_without_gap_filling(self):
        path,c,config,rows,write,_=fixture(self.tmp.name,n=8);del rows[3];write()
        c=replace(c,dataset_sha256=sha256(path));config['dataset_sha256']=sha256(path)
        d=asdict(c);d['sensor_to_body']=c.sensor_to_body.tolist()
        (Path(self.tmp.name)/'contract.json').write_text(json.dumps(d));(Path(self.tmp.name)/'configuration.json').write_text(json.dumps(config))
        r=self.execute(path);self.assertEqual(r['status'],'stopped');self.assertIn('missing_or_overlapping',r['failure'])
        self.assertAlmostEqual(r['final_time_s'],.12)

    def test_invalid_IMU_stops_but_missing_baro_does_not(self):
        for kind in ['pressure_hpa','gx']:
            with tempfile.TemporaryDirectory() as temp:
                path,c,config,rows,write,_=fixture(temp,n=8);rows[2][kind]='nan';write()
                c=replace(c,dataset_sha256=sha256(path));config['dataset_sha256']=sha256(path)
                d=asdict(c);d['sensor_to_body']=c.sensor_to_body.tolist()
                (Path(temp)/'contract.json').write_text(json.dumps(d));(Path(temp)/'configuration.json').write_text(json.dumps(config))
                r=run_recording(path,Path(temp)/'contract.json',Path(temp)/'configuration.json')
                self.assertEqual(r['status'],'completed' if kind=='pressure_hpa' else 'stopped')

    def test_stage72_integration_and_no_measurement_reuse(self):
        path,c,config,rows,write,save=fixture(self.tmp.name,n=65)
        initial=config['initialization'];initial['method']='stage72_static';initial['window_start_s']=.04;initial['window_end_s']=2.0
        initial['independent_rest_evidence']='SYNTHETIC independently asserted physical fixture'
        initial['policy']=dict(minimum_duration_s=1.5,maximum_force_norm_error_mps2=.3,maximum_rate_radps=.003,
            minimum_field_sine=.1,maximum_attitude_sigma_rad=.14,confidence=.99)
        initial['imu_window_covariance']=np.kron(np.eye(50),np.diag([.001**2]*3+[1e-6**2]*3)).tolist();save()
        r=self.execute(path);self.assertEqual(r['status'],'completed')
        self.assertEqual(r['history'][0]['time_s'],2.0)
        self.assertTrue(all(i['time_s']>2.0 for i in r['innovations']))
        self.assertEqual(len(r['history']),16)

    def test_no_coverage_not_reported_as_completed_replay(self):
        path,c,config,rows,write,save=fixture(self.tmp.name,n=5)
        config['initialization']['time_s']=1.;save()
        r=self.execute(path);self.assertEqual(r['status'],'stopped')
        self.assertEqual(r['failure'],'no_post_initialization_IMU_coverage')

    def test_cached_pressure_only_corrected_once(self):
        path,c,config,rows,write,save=fixture(self.tmp.name,n=8)
        for key in ('pressure_id','pressure_us','pressure_hpa'):rows[1][key]=rows[0][key]
        write();config['dataset_sha256']=sha256(path);c=replace(c,dataset_sha256=sha256(path))
        d=asdict(c);d['sensor_to_body']=c.sensor_to_body.tolist()
        (Path(self.tmp.name)/'contract.json').write_text(json.dumps(d));(Path(self.tmp.name)/'configuration.json').write_text(json.dumps(config))
        r=self.execute(path);self.assertEqual(r['status'],'completed')
        self.assertEqual(sum(x['sensor']=='pressure' for x in r['innovations']),7)
        self.assertEqual(sum(x['reason']=='duplicate_or_cached' for x in r['skipped']),1)

    def test_plotting_verified_fixture_results(self):
        path,*_=fixture(self.tmp.name,n=6);r=self.execute(path)
        plot_replay(r,Path(self.tmp.name))
        self.assertGreater((Path(self.tmp.name)/'navigation_bias_innovations.png').stat().st_size,1000)
        self.assertGreater((Path(self.tmp.name)/'uncertainty.png').stat().st_size,1000)


class ActualRecordingTests(unittest.TestCase):
    def test_every_actual_CSV_refuses_without_evidence(self):
        for path in ROOT.glob('Honeywell*.csv'):
            rec=load_csv(path)
            with self.assertRaises(UnverifiedRecording):adapt(rec)
            result=run_recording(path)
            self.assertEqual(result['status'],'refused');self.assertEqual(result['history'],[])

    def test_raw_and_stationary_are_same_experiment(self):
        a=load_csv(ROOT/'Honeywell_Static_RAW_20261112_223142.csv');b=load_csv(ROOT/'Honeywell_Static_STATIONARY_20261112_223142.csv')
        self.assertEqual(a.sha256,b.sha256);self.assertEqual(len(a.rows),2444)

    def test_exact_corrupt_timestamp_not_fixed_or_integrated(self):
        rec=load_csv(ROOT/'Honeywell_20261112_175923.csv');audit=assess(rec)
        self.assertEqual(rec.rows[4769]['time_ms'],'572406896')
        self.assertIn(4772,audit['timing']['nonincreasing_lines'])
        self.assertIn(4771,audit['timing']['diagnostic_gap_lines'])

    def test_frozen_fusion_and_incomplete_calibration_detected(self):
        audit=assess(load_csv(ROOT/'Honeywell_Static_RAW_20261112_223142.csv'))
        self.assertEqual(audit['vectors']['quaternion']['unique_vectors'],1)
        self.assertEqual(audit['vectors']['gravity']['unique_vectors'],1)
        self.assertEqual(audit['field_statistics']['cal_accel']['maximum'],0)
        self.assertEqual(audit['field_statistics']['relative_alt_m']['finite'],2408)


if __name__=='__main__':unittest.main()
