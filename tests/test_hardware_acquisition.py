"""Stage 8.1 synthetic serial packets, simulated register values and workflows."""
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from honeywell_nav.acquisition_protocol import DATA_FIELDS,frame,parse,SequenceTracker,decode_dps_coefficients,compensate_dps
from honeywell_nav.acquisition_logger import Recorder,reexport,digest
from honeywell_nav.acquisition_admission import promote_capture,REQUIRED_EVIDENCE
from honeywell_nav.recorded_sensors import load_csv,adapt,UnverifiedRecording
from honeywell_nav.sensor_calibration import (characterize_gyro,affine_accelerometer,magnetic_ellipsoid,verify_mounting,pressure_characterization,temperature_model)
from honeywell_nav.sensor_calibration import allan_deviation
from analyze_acquisition import analyze


def data_packet(seq=10,boot=1,tick=50000,**updates):
    f={k:'0' for k in DATA_FIELDS}
    f.update(bno_start_us=str(tick-200),bno_end_us=str(tick-100),bno_ok='1',ax_count='1',ay_count='-20',az_count='980',
        gx_count='16',gy_count='-32',gz_count='0',mx_count='320',my_count='32',mz_count='720',
        bno_temp_raw='25',calibration='0',self_test='15',sys_status='6',unit_sel='0',mode='7',axis_map='36',axis_sign='0',
        bno_freshness='-1',dps_enabled='1',dps_state='0',dps_status='16',dps_new='1',dps_id=str(seq),
        raw_temperature='0',raw_pressure='0',temperature_c='20.000000',pressure_pa='100000.000000',
        t_cmd_us=str(tick-40000),t_ready_us=str(tick-30000),p_cmd_us=str(tick-20000),p_ready_us=str(tick-1000))
    f.update({k:str(v) for k,v in updates.items()})
    return frame('D',boot,seq,tick,[f[k] for k in DATA_FIELDS])


def metadata(boot=1):
    values=dict(firmware='8.1.0',build='SYNTHETIC_TEST',board_profile='arduino_avr_uno',
        time_semantics='MCU_observation_bounds_not_conversion_epochs',bno_freshness='unknown_poll_not_conversion',metadata_end='1')
    return b''.join(frame('M',boot,i,1000+i,[k,v]) for i,(k,v) in enumerate(values.items()))


def synthetic_capture(root):
    dest=Path(root)/'capture'
    with Recorder(dest,asset_description='SYNTHETIC no hardware',session_uuid='synthetic-run') as r:
        r.consume(metadata()+data_packet(),host_utc='2026-11-15T00:00:00+00:00',host_monotonic_ns=100)
        r.consume(data_packet(seq=11,tick=100000,dps_id=11),host_utc='2026-11-15T00:00:01+00:00',host_monotonic_ns=200)
    return dest


class ProtocolTests(unittest.TestCase):
    def test_CRC_known_standard_and_roundtrip(self):
        import binascii
        self.assertEqual(binascii.crc_hqx(b'123456789',0xFFFF),0x29B1)
        p=parse(data_packet());self.assertEqual(p.fields['az_count'],'980');self.assertEqual(len(p.tokens),len(DATA_FIELDS))

    def test_corrupt_incomplete_nonASCII_and_missing_fields(self):
        good=data_packet()
        for raw in [good.replace(b'980',b'981'),good[:-1],b'garbage\n',good[:-8]+b'\xff*0000\n',frame('D',1,1,1,['0'])]:
            with self.assertRaises(ValueError):parse(raw)

    def test_unsigned_fractional_and_overflow_rejected(self):
        for seq in ['1.2','-1',2**32]:
            with self.assertRaises(ValueError):parse(frame('M',1,seq,1,['key','value']))

    def test_sequence_gap_repeat_and_conflicting_reuse(self):
        tracker=SequenceTracker();tracker.check(parse(data_packet()))
        _,flags,accepted=tracker.check(parse(data_packet(seq=13,tick=100000)))
        self.assertIn('sequence_gap:2',flags);self.assertTrue(accepted)
        self.assertFalse(tracker.check(parse(data_packet(seq=13,tick=100000)))[2])
        with self.assertRaises(ValueError):tracker.check(parse(data_packet(seq=13,tick=100000,ax_count=20)))

    def test_micros_rollover_uses_firmware_extension_not_inference(self):
        tracker=SequenceTracker();tracker.check(parse(data_packet(tick=2**32-1000)))
        _,flags,_=tracker.check(parse(data_packet(seq=11,tick=2**32+50000)))
        self.assertIn('micros_rollover_extended_by_firmware',flags)
        with self.assertRaises(ValueError):tracker.check(parse(data_packet(seq=12,tick=50000)))

    def test_boot_reset_supported_but_reused_identity_refused(self):
        tracker=SequenceTracker();tracker.check(parse(data_packet()))
        segment,flags,_=tracker.check(parse(frame('M',2,0,10,['firmware','8.1.0'])))
        self.assertEqual(segment,1);self.assertIn('boot_change',flags)
        with self.assertRaises(ValueError):tracker.check(parse(frame('M',1,0,10,['firmware','8.1.0'])))

    def test_BNO_freshness_cannot_be_claimed(self):
        with self.assertRaises(ValueError):parse(data_packet(bno_freshness=1))

    def test_failed_read_preserves_missing_not_zero(self):
        f={k:'NA' for k in DATA_FIELDS[3:27]}
        p=parse(data_packet(bno_ok=0,**f));self.assertEqual(p.fields['ax_count'],'NA')
        with self.assertRaises(ValueError):parse(data_packet(ax_count='NA'))

    def test_simulated_DPS_ready_and_cached_responses(self):
        self.assertEqual(parse(data_packet(dps_new=0,dps_status=0)).fields['dps_new'],'0')
        for changes in [dict(dps_status=0),dict(dps_enabled=0),dict(dps_id=0),dict(p_ready_us=20000),dict(pressure_pa='NA')]:
            with self.assertRaises(ValueError):parse(data_packet(**changes))

    def test_simulated_factory_coefficients_and_compensation(self):
        # Packed c0=40,c1=2,c00=100000, others zero. No invented real calibration.
        raw=[2,128,2,24,106,0,0,0]+[0]*10
        c=decode_dps_coefficients(raw);self.assertEqual(c[:4],(40,2,100000,0))
        self.assertEqual(compensate_dps(0,0,c),(20,100000))
        negative=decode_dps_coefficients([255]*18);self.assertEqual(negative,(-1,)*9)
        with self.assertRaises(ValueError):compensate_dps(2**23,0,c)


class LoggerTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def test_lossless_raw_corruption_and_partial_tail(self):
        raw=metadata()+b'bad packet\n'+data_packet()+b'partial\xff'
        out=self.root/'capture'
        with Recorder(out,asset_description='SYNTHETIC') as r:
            r.consume(raw[:51]);r.consume(raw[51:])
        self.assertEqual((out/'telemetry.bin').read_bytes(),raw)
        m=json.loads((out/'manifest.json').read_text());self.assertEqual(m['counts']['corrupt_packets'],1)
        self.assertFalse(m['navigation_admitted']);self.assertIn('incomplete_tail_retained',(out/'events.jsonl').read_text())

    def test_unit_mapping_and_unverified_epochs_left_blank(self):
        out=synthetic_capture(self.root)
        with (out/'telemetry.csv').open() as f:row=next(csv.DictReader(f))
        self.assertEqual(float(row['az']),9.8);self.assertEqual(float(row['gx']),1.)
        self.assertEqual(float(row['mx']),20.);self.assertEqual(float(row['pressure_pa']),100000)
        for field in ('imu_counter','imu_start_us','imu_end_us','mag_counter','mag_us','pressure_us'):self.assertEqual(row[field],'')
        self.assertEqual(row['cal_sys'],'0');self.assertIn('calibration_not_all_3',row['flags'])
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(out/'telemetry.csv'))

    def test_exact_CSV_reexport_from_raw_AND_saved_receipts(self):
        out=synthetic_capture(self.root);new=self.root/'again';reexport(out,new)
        self.assertEqual((out/'telemetry.csv').read_bytes(),(new/'telemetry.csv').read_bytes())
        self.assertEqual((out/'telemetry.bin').read_bytes(),(new/'telemetry.bin').read_bytes())

    def test_oversized_messages_retained_and_next_packet_resynchronizes(self):
        out=self.root/'capture';raw=b'x'*4000+b'\n'+metadata()+data_packet()
        with Recorder(out,asset_description='SYNTHETIC') as r:r.consume(raw)
        self.assertEqual((out/'telemetry.bin').read_bytes(),raw)
        m=json.loads((out/'manifest.json').read_text());self.assertEqual(m['counts']['data_rows'],1);self.assertEqual(m['counts']['corrupt_packets'],1)

    def test_duplicate_packet_does_not_duplicate_CSV(self):
        out=self.root/'capture'
        with Recorder(out,asset_description='SYNTHETIC') as r:r.consume(metadata()+data_packet()+data_packet())
        m=json.loads((out/'manifest.json').read_text());self.assertEqual(m['counts']['data_rows'],1);self.assertEqual(m['counts']['repeated_packets'],1)

    def test_metadata_and_receipt_times_are_separate(self):
        out=synthetic_capture(self.root);m=json.loads((out/'manifest.json').read_text())
        self.assertEqual(m['boot_metadata']['1']['build'],'SYNTHETIC_TEST')
        with (out/'telemetry.csv').open() as f:row=next(csv.DictReader(f))
        self.assertEqual(row['device_us'],'50000');self.assertEqual(row['host_monotonic_ns'],'100')
        self.assertEqual(row['host_received_utc'],'2026-11-15T00:00:00+00:00')

    def test_bad_readback_never_exports_guessed_units(self):
        out=self.root/'capture'
        with Recorder(out,asset_description='SYNTHETIC') as r:r.consume(metadata()+data_packet(unit_sel=2))
        with (out/'telemetry.csv').open() as f:row=next(csv.DictReader(f))
        self.assertEqual(row['gx'],'');self.assertEqual(row['gx_count'],'16')
        self.assertIn('configuration_readback_mismatch',row['flags'])

    def test_capture_analyzer_does_not_claim_synchronization(self):
        out=synthetic_capture(self.root);r=analyze(out)
        self.assertEqual(r['boots']['1']['completed_DPS_conversions'],2)
        self.assertFalse(r['boots']['1']['physical_cross_sensor_synchronization_verified'])

    def test_no_overwrite_and_tamper_detection(self):
        out=synthetic_capture(self.root)
        with self.assertRaises(FileExistsError):Recorder(out,asset_description='SYNTHETIC')
        with (out/'telemetry.bin').open('ab') as f:f.write(b'bad')
        with self.assertRaises(ValueError):reexport(out,self.root/'again')

    def test_contract_requires_physical_evidence_and_independent_times(self):
        out=synthetic_capture(self.root);proof=self.root/'proof.json';proof.write_text('{}')
        with self.assertRaises(KeyError):promote_capture(out,proof,self.root/'promoted')

    def test_explicit_synthetic_evidence_roundtrip_Stage8_adapter(self):
        out=synthetic_capture(self.root);artifact=self.root/'SYNTHETIC_REFERENCE.txt';artifact.write_text('SYNTHETIC, NOT PHYSICAL VERIFICATION')
        timing=self.root/'SYNTHETIC_TIMING.csv'
        keys=['seq','imu_counter','imu_start_us','imu_end_us','mag_counter','mag_us','pressure_counter','pressure_us']
        with timing.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(keys);w.writerow([10,1,10000,49000,1,49000,1,40000]);w.writerow([11,2,49000,99000,2,99000,2,90000])
        proof=dict(capture_manifest_sha256=digest(out/'manifest.json'),boot=1,firmware_build='SYNTHETIC_TEST',
            evidence={key:dict(path=artifact.name,sha256=digest(artifact),verification='SYNTHETIC test assertion only') for key in REQUIRED_EVIDENCE},
            timing_csv=timing.name,timing_sha256=digest(timing),sensor_to_body=np.eye(3).tolist(),
            status_requirements=[['sys_error',0],['mode',7]],maximum_interval_s=.1)
        calibration=self.root/'SYNTHETIC_CALIBRATION.json'
        calibration.write_text(json.dumps(dict(accel=dict(correction=np.diag([2,1,1]).tolist(),offset=[0,0,0]),
            gyro=dict(correction=np.eye(3).tolist(),offset=[0,0,0]),uncertainty_handling='SYNTHETIC exact factors; not physical calibration')))
        proof['evidence']['IMU_calibration'].update(path=calibration.name,sha256=digest(calibration))
        path=self.root/'proof.json';path.write_text(json.dumps(proof))
        csv_path,contract=promote_capture(out,path,self.root/'promoted');data=adapt(load_csv(csv_path),contract)
        self.assertEqual(len(data.events),6);assert_allclose(data.events[0].value,100000) if data.events[0].kind=='pressure' else None
        imu=[e for e in data.events if e.kind=='imu'][0];assert_allclose(imu.value.angular_rate_ib_b,[np.pi/180,-2*np.pi/180,0])
        assert_allclose(imu.value.specific_force_b[0],.02)


class CalibrationTests(unittest.TestCase):
    def test_Allan_deviation_is_not_silently_resampled(self):
        rng=np.random.default_rng(8103);a=rng.normal(size=(2000,3))*.01;t=np.arange(2000)*.01
        result=allan_deviation(a,t,cluster_sizes=[1,10,100],maximum_relative_jitter=.001,provenance='SYNTHETIC uniform conversion times')
        self.assertLess(np.mean(result['points'][2]['deviation']),np.mean(result['points'][0]['deviation'])/5)
        t[1000:]+=.1
        with self.assertRaises(ValueError):allan_deviation(a,t,cluster_sizes=[1,10],maximum_relative_jitter=.001,provenance='SYNTHETIC gap')

    def test_gyro_mean_is_not_bias_without_independent_pose(self):
        rng=np.random.default_rng(8100);samples=rng.normal(size=(200,3))*.001
        r=characterize_gyro(samples,np.arange(200)*.05,block_samples=20,provenance='SYNTHETIC verified SI',independent_rest_evidence='SYNTHETIC fixture')
        self.assertFalse(r['bias_identified']);self.assertNotIn('conditional_bias_radps',r)

    def test_gyro_Earth_rotation_is_removed_conditionally(self):
        omega=np.array([0,0,7.292115e-5]);rot=Rotation.from_euler('xyz',[10,20,30],degrees=True).as_matrix();bias=np.array([.001,-.002,.003])
        r=characterize_gyro(np.tile(rot.T@omega+bias,(200,1)),np.arange(200)*.05,block_samples=20,
            provenance='SYNTHETIC SI',independent_rest_evidence='SYNTHETIC fixture',rotation_eb=rot,earth_rate_e_radps=omega)
        assert_allclose(r['conditional_bias_radps'],bias,atol=1e-16)

    def test_gyro_requires_independent_rest(self):
        with self.assertRaises(ValueError):characterize_gyro(np.zeros((200,3)),np.arange(200),block_samples=20,provenance='SI',independent_rest_evidence='')

    def test_affine_accelerometer_known_pose_and_holdout(self):
        rng=np.random.default_rng(8101);true=np.vstack((np.eye(3),-np.eye(3)))*9.8
        distortion=np.diag([1.02,.99,1.01]);bias=np.array([.1,-.05,.02]);z=true@distortion.T+bias
        hold=rng.normal(size=(20,3));hold*=9.8/np.linalg.norm(hold,axis=1)[:,None]
        r=affine_accelerometer(z,true,sigma_mps2=.01,provenance='SYNTHETIC independently known poses',
            holdout_measured_mps2=hold@distortion.T+bias,holdout_known_mps2=hold)
        self.assertTrue(r['accepted']);assert_allclose(r['offset_mps2'],bias,atol=1e-14)
        assert_allclose(r['correction'],np.linalg.inv(distortion),atol=1e-14)

    def test_accelerometer_degenerate_poses_refused(self):
        z=np.tile([0,0,9.8],(6,1))
        with self.assertRaises(ValueError):affine_accelerometer(z,z,sigma_mps2=.01,provenance='SYNTHETIC',holdout_measured_mps2=z,holdout_known_mps2=z)

    def test_accelerometer_failed_independent_holdout_not_hidden(self):
        x=np.vstack((np.eye(3),-np.eye(3)))*9.8
        r=affine_accelerometer(x,x,sigma_mps2=.01,provenance='SYNTHETIC',holdout_measured_mps2=x+1,holdout_known_mps2=x)
        self.assertFalse(r['accepted'])

    def test_magnetic_hard_soft_iron_fit_and_ambiguity(self):
        rng=np.random.default_rng(8102);x=rng.normal(size=(200,3));x*=50e-6/np.linalg.norm(x,axis=1)[:,None]
        d=np.array([[1.2,.05,0],[.05,.9,.02],[0,.02,1.1]]);bias=np.array([8,-4,3])*1e-6
        raw=x@d.T+bias
        r=magnetic_ellipsoid(raw[:150],field_norm_t=50e-6,sigma_t=.1e-6,holdout_sensor_t=raw[150:],provenance='SYNTHETIC independent norm')
        self.assertTrue(r['accepted']);self.assertFalse(r['mounting_identified'])
        assert_allclose(r['hard_iron_t'],bias,atol=1e-10);assert_allclose(r['soft_iron'],np.linalg.inv(d),atol=1e-5)

    def test_magnetic_planar_data_refused(self):
        theta=np.linspace(0,2*np.pi,100);z=np.column_stack((np.cos(theta),np.sin(theta),np.zeros(100)))*50e-6
        with self.assertRaises(ValueError):magnetic_ellipsoid(z,field_norm_t=50e-6,sigma_t=.1e-6,holdout_sensor_t=z[:20],provenance='SYNTHETIC degenerate plane')

    def test_mounting_rotation_and_single_direction_ambiguity(self):
        rot=Rotation.from_euler('xyz',[20,-10,30],degrees=True).as_matrix();a=np.vstack((np.eye(3),-np.eye(3)))
        r=verify_mounting(a,a@rot.T,maximum_rms_angle_rad=.01,provenance='SYNTHETIC body references');self.assertTrue(r['accepted'])
        assert_allclose(r['sensor_to_body'],rot,atol=1e-14)
        with self.assertRaises(ValueError):verify_mounting(np.tile([0,0,1],(6,1)),np.tile([0,0,1],(6,1)),maximum_rms_angle_rad=.01,provenance='SYNTHETIC')

    def test_pressure_cached_ids_and_shared_baseline(self):
        p=np.full(100,100000.)
        r=pressure_characterization(p,range(100),block_samples=10,independent_rest_evidence='SYNTHETIC fixture',independent_reference_variance_pa2=4,provenance='SYNTHETIC fresh')
        self.assertEqual(r['candidate_baseline_variance_pa2'],4)
        with self.assertRaises(ValueError):pressure_characterization(p,[0]*100,block_samples=10,independent_rest_evidence='SYNTHETIC',independent_reference_variance_pa2=0,provenance='SYNTHETIC')

    def test_temperature_range_and_no_extrapolation(self):
        t=np.linspace(10,40,10);bias=(t-25)[:,None]*np.array([[.001,.002,-.001]])
        r=temperature_model(t,bias,provenance='SYNTHETIC measured bias/reference',minimum_span_c=20)
        assert_allclose(r['slope_per_c'],[.001,.002,-.001]);self.assertEqual(r['valid_temperature_range_c'],[10,40])
        with self.assertRaises(ValueError):temperature_model(np.ones(10),bias,provenance='SYNTHETIC',minimum_span_c=20)


if __name__=='__main__':unittest.main()
