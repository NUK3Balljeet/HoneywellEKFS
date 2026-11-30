"""Stage 9.4 orchestration tests; synthetic fixtures never certify hardware."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('final_ekf', ROOT/'Honeywell_Final_EKF.py')
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)


class FinalExecutableTests(unittest.TestCase):
    def test_geodetic_and_attitude_export(self):
        from honeywell_nav.frames import geodetic_to_ecef, ned_to_ecef
        from scipy.spatial.transform import Rotation
        for lat, lon in [(45, -93), (0, 0), (90, 20), (-89.99, 170)]:
            a, b = np.deg2rad([lat, lon]); q = Rotation.from_matrix(ned_to_ecef(a, b)).as_quat()
            x = np.r_[geodetic_to_ecef(a, b, 250), np.zeros(3), q[3], q[:3], np.zeros(8)]
            row = app.navigation_row(0, x, np.eye(17))
            self.assertAlmostEqual(row['latitude_deg'], lat, places=8)
            self.assertAlmostEqual(row['longitude_deg'], lon, places=8)
            self.assertAlmostEqual(row['ellipsoid_altitude_m'], 250, places=6)
            self.assertAlmostEqual(row['roll_deg'], 0, places=8)

    def test_no_data_refuses_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            self.assertEqual(app.main(['real-fusion', '--output', str(output)]), 2)
            self.assertFalse(json.loads((output/'summary.json').read_text())['navigation_admitted'])
            with self.assertRaises(FileExistsError):
                app.main(['real-fusion', '--output', str(output)])

    def fusion_fixture(self, tmp):
        from test_real_sensor_integration import fixture
        from honeywell_nav.state import OscillatorState
        from honeywell_nav.sensor_replay import ReplaySeed
        from honeywell_nav.sensor_measurements.barometric import BarometerModel, PressureReference, PressureChecks, BarometerTracker
        from honeywell_nav.sensor_measurements.magnetic import MagnetometerModel, LocalMagneticReference, MagneticCalibration, MagneticChecks
        from honeywell_nav.doppler import DopplerTracker, SatelliteState, DopplerModel, prepare_batch
        from honeywell_nav.sensor_measurements.common import Acquisition
        from honeywell_nav.process_noise import ProcessNoise, NoiseDensity
        from honeywell_nav.oscillator import FrequencyNoise
        from honeywell_nav.recorded_sensors import sha256
        path, contract, cfg, _, _, _ = fixture(tmp, n=4, asynchronous=True)
        initial = cfg['initialization']; state = OscillatorState.from_vector(initial['state'])
        baro = cfg['barometric']; mag = cfg['magnetic']; p = np.asarray(initial['joint_covariance'])
        model = BarometerModel(PressureReference(**baro['reference']), PressureChecks(**baro['checks']))
        tracker = BarometerTracker(model, p[:17, :17], timestamp_s=0,
            bias_variance_m2=p[18, 18], bias_rw_m_per_sqrt_s=.001)
        tracker.cross = p[:17, 17:].copy(); tracker.nuisance = p[17:, 17:].copy()
        rf = DopplerTracker(tracker, ['fixture_tx'], np.array([[1e-18]]))
        seed = app.FusionSeed(state, tracker._joint(), 0, 'SYNTHETIC independent seed', frozenset())
        satellite = SatelliteState('fixture', 'SYNTHETIC', state.position_e+[700000, 0, 0], [0, 7000, 0],
            1e9, 0, 'fixture_tx', .08, 'SYNTHETIC software test orbit')
        dm = DopplerModel((satellite,), timestamp_s=.08, lever_arm_b_m=[0, 0, 0])
        batch = prepare_batch((satellite,), [Acquisition('SYNTHETIC RF', 'test', '1', .08, True)],
            dm.predict(state).value.tolist(), np.eye(1), unit='Hz')
        proof = dict(path=str(path), sha256=sha256(path), verification='SYNTHETIC fixture only')
        admission = {k: proof for k in app.RF_REQUIREMENTS}
        admission.update(scenario_kind='synthetic_test_fixture', sensor_sha256=contract.dataset_sha256)
        noise = ProcessNoise(**{k: NoiseDensity(**v) for k, v in cfg['noise'].items()})
        return dict(sensor_csv=path, contract_path=Path(tmp)/'contract.json', admission=admission, seed=seed,
            rf_tracker=rf, noise=FrequencyNoise(noise, **cfg['clock_diffusion']), noise_evidence=cfg['noise_evidence'],
            max_step_s=.02, magnetic_model=MagnetometerModel(LocalMagneticReference(**mag['reference']),
                MagneticCalibration(**mag['calibration']), MagneticChecks(**mag['checks'])),
            magnetic_covariance_t2=mag['covariance_sensor_t2'], pressure_variance_pa2=baro['variance_pa2'],
            rf_events=[dict(batch=batch, model=dm, evidence={k: proof for k in app.RF_REQUIREMENTS})])

    def test_simultaneous_event_transport_retains_nuisances(self):
        with tempfile.TemporaryDirectory() as tmp:
            value = self.fusion_fixture(tmp)
            result = app.run_real_fusion(value, synthetic_test_fixture=True)
            self.assertTrue(result['all_measurements_synthetic'])
            self.assertEqual(len(result['history']), 5)
            self.assertEqual(sum(x['sensor']=='doppler' for x in result['innovations']), 1)
            self.assertEqual(value['rf_tracker'].tracker._joint().shape, (20, 20))
            self.assertTrue(all(x['accepted'] for x in result['innovations']))

    def test_fixture_cannot_enter_real_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                app.run_real_fusion(self.fusion_fixture(tmp))

    def test_missing_rf_proof_rejected_before_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            value = self.fusion_fixture(tmp)
            value['rf_events'][0]['evidence']['absolute_utc_mapping'] = dict(path=value['sensor_csv'], sha256='0'*64, verification='bad')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                app.run_real_fusion(value, synthetic_test_fixture=True)
            self.assertEqual(value['rf_tracker'].tracker.time, 0)


if __name__ == '__main__':
    unittest.main()
