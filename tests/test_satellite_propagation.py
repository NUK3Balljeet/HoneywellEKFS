"""Offline archives, independent Vallado references, frame/time and Doppler tests."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from dataclasses import replace
import hashlib
import json
import warnings
import re

import numpy as np
from numpy.testing import assert_allclose
from astropy import units as u
from astropy.time import Time, TimeDelta
from astropy.coordinates import EarthLocation, ITRS, AltAz, CartesianRepresentation
from astropy.utils import iers
import erfa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))

from honeywell_nav.orbits.time_frames import (ArchivedTimeFrames, UtcEpoch, FilterEpochMapping,
                                              EarthOrientationUnavailable, LeapSecondPolicyError)
from honeywell_nav.orbits.tle import TleRecord, load_tles, select_tle, checksum
from honeywell_nav.orbits.propagation import (OrbitPropagator, StaleTleError, Sgp4PropagationError,
                                             CarrierAssignment)
from honeywell_nav.orbits.visibility import elevation
from honeywell_nav.frames import geodetic_to_ecef
from honeywell_nav.doppler import DopplerModel, DopplerTracker, prepare_batch, SPEED_OF_LIGHT_MPS
from honeywell_nav.state import NominalState, OscillatorState
from honeywell_nav import EarthModel, ImuSample
from honeywell_nav.oscillator import FrequencyNoise
from honeywell_nav.process_noise import (ProcessNoise, NoiseDensity, ACCEL_UNIT, GYRO_UNIT,
                                        ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT)
from honeywell_nav.covariance import predict_with_covariance
from honeywell_nav.sensor_measurements.common import Acquisition
from honeywell_nav.sensor_measurements.barometric import BarometerModel, BarometerTracker, PressureReference, PressureChecks

DATA = Path(__file__).parent/'data'/'orbits'
EPOCH = UtcEpoch('2026-11-14T12:00:00Z')


def setUpModule():
    global _warning_context, _warning_records
    _warning_context = warnings.catch_warnings(record=True)
    _warning_records = _warning_context.__enter__()
    warnings.simplefilter('always', RuntimeWarning)


def tearDownModule():
    _warning_context.__exit__(None, None, None)
    unexpected = [w for w in _warning_records if 'roundoff-scale negative eigenvalue' not in str(w.message)]
    if unexpected:
        raise AssertionError([str(w.message) for w in unexpected])
    values = [float(re.search(r'eigenvalue ([^;]+)', str(w.message)).group(1)) for w in _warning_records]
    print(f'\nOrbital integration covariance warnings recorded={len(values)}, minimum scaled eigenvalue={min(values,default=0):.6g}; no clipping')


def archive(predictions=True):
    return ArchivedTimeFrames(DATA/'finals2000A.all', DATA/'Leap_Second.dat',
                               allow_predictive_eop=predictions, provenance='explicit archived IERS package snapshot')


def epoch_plus(epoch, seconds, frames):
    with frames.context():
        time = frames.parse(epoch)+TimeDelta(seconds, format='sec')
        time.precision = 9
        return UtcEpoch(time.utc.isot+'Z')


def verification_records():
    lines = (DATA/'SGP4-VER.TLE').read_text().splitlines()
    result = {}
    for i, line in enumerate(lines):
        if line.startswith('1 ') and int(line[2:7]) in (5, 4632, 6251, 8195, 28872):
            record = TleRecord.parse('Vallado '+line[2:7], line[:69], lines[i+1][:69],
                                     source='published Vallado SGP4-VER.TLE via sgp4 2.27')
            result[record.norad_id] = record
    return result


class ArchiveAndTleTests(unittest.TestCase):
    def test_archives_hashes_and_actual_constellations(self):
        manifest = json.loads((DATA/'archive_manifest.json').read_text())
        for filename, metadata in manifest.items():
            raw = (DATA/filename).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), metadata['sha256'])
        iridium = load_tles(DATA/'iridium_next.tle', source='archived CelesTrak Iridium NEXT')
        orbcomm = load_tles(DATA/'orbcomm.tle', source='archived CelesTrak ORBCOMM')
        self.assertEqual(len(iridium), 80)
        self.assertEqual(len(orbcomm), 14)
        self.assertEqual(iridium[0].norad_id, 41917)
        self.assertEqual(orbcomm[0].norad_id, 25118)
        self.assertTrue(iridium[0].name.startswith('IRIDIUM'))
        self.assertTrue(orbcomm[0].name.startswith('ORBCOMM'))
        original = [x for x in (DATA/'iridium_next.tle').read_text().splitlines() if x.startswith('1 ')][0]
        self.assertEqual(iridium[0].line1, original)
        self.assertEqual(iridium[0].epoch_utc.isot, '2026-11-14T05:41:46.296096Z')

    def test_malformed_checksum_length_catalog_and_epoch(self):
        record = load_tles(DATA/'orbcomm.tle', source='archive')[0]
        with self.assertRaises(ValueError):
            TleRecord.parse(record.name, record.line1, record.line2, source='archive', expected_norad_id=41917)
        for line1, line2 in ((record.line1[:-1]+'0', record.line2), (record.line1+' ', record.line2),
                             (record.line1, record.line2[:2]+'99999'+record.line2[7:])):
            with self.assertRaises(ValueError):
                TleRecord.parse(record.name, line1, line2, source='archive')
        line = record.line1[:20]+'999.00000000'+record.line1[32:68]
        line += str(checksum(line))
        with self.assertRaises(ValueError):
            TleRecord.parse(record.name, line, record.line2, source='archive')

    def test_select_tle_identity_epoch_and_age_policy(self):
        frames = archive()
        records = load_tles(DATA/'iridium_next.tle', source='archive')
        selected = select_tle(records, 41917, EPOCH, frames)
        self.assertEqual(selected.norad_id, 41917)
        with self.assertRaises(KeyError):
            select_tle(records, 99999, EPOCH, frames)
        with self.assertRaises(ValueError):
            select_tle(records, '41917', EPOCH, frames)
        future = epoch_plus(selected.epoch_utc, -3600, frames)
        with self.assertRaises(ValueError):
            select_tle(records, 41917, future, frames)
        self.assertEqual(select_tle(records, 41917, future, frames, allow_future_tle=True), selected)
        service = OrbitPropagator(frames, maximum_tle_age_days=0.01)
        with self.assertRaises(StaleTleError):
            service.propagate(selected, EPOCH)
        with self.assertRaises(StaleTleError):
            OrbitPropagator(frames, maximum_tle_age_days=3).propagate(selected, future)

    def test_published_sgp4_reference_cases_near_and_deep_space(self):
        records = verification_records()
        expected, catalog = [], None
        for line in (DATA/'tcppver.out').read_text().splitlines():
            if line.endswith(' xx'):
                catalog = int(line.split()[0]); continue
            if catalog in (5, 4632, 6251, 8195):
                columns = line.split()
                if len(columns) >= 7:
                    expected.append((catalog, float(columns[0]), np.array(columns[1:7], float)))
        frames = archive()
        service = OrbitPropagator(frames, maximum_tle_age_days=10, allow_future_tle=True)
        maximum_position, maximum_velocity, tested = 0.0, 0.0, 0
        for catalog in (5, 4632, 6251, 8195):
            samples = [row for row in expected if row[0] == catalog][:6]
            for _, minutes, golden in samples:
                record = records[catalog]
                epoch = epoch_plus(record.epoch_utc, minutes*60, frames)
                r, v = service.teme(record, epoch)
                expected_r, expected_v = golden[:3]*1000, golden[3:]*1000
                maximum_position = max(maximum_position, np.max(np.abs(r-expected_r)))
                maximum_velocity = max(maximum_velocity, np.max(np.abs(v-expected_v)))
                assert_allclose(r, expected_r, atol=1e-4, rtol=0)
                assert_allclose(v, expected_v, atol=2e-6, rtol=0)
                tested += 1
        self.assertGreaterEqual(tested, 16)
        print(f'\nVallado golden cases={tested}, max component TEME error={maximum_position:.6g} m, {maximum_velocity:.6g} m/s')

    def test_sgp4_error_status_not_ignored(self):
        record = verification_records()[28872]  # published decaying verification object
        frames = archive()
        service = OrbitPropagator(frames, maximum_tle_age_days=3)
        # Published verification fixture reports decay at +55 min. At +1000 min
        # SGP4 returns status 0, so that epoch cannot test error propagation.
        from sgp4.api import Satrec
        reference = Satrec.twoline2rv(record.line1, record.line2)
        status, _, _ = reference.sgp4(reference.jdsatepoch, reference.jdsatepochF+55/1440)
        self.assertEqual(status, 6, "fixture must actually exercise SGP4 decay status")
        with self.assertRaises(Sgp4PropagationError):
            service.teme(record, epoch_plus(record.epoch_utc, 55*60, frames))


class TimeAndFrameTests(unittest.TestCase):
    def test_explicit_utc_and_invalid_leap_labels(self):
        for bad in ('2026-11-14T12:00:00', '2026-11-14 12:00:00Z', 1234, '2026-11-14T12:00:00+00:00'):
            with self.assertRaises(ValueError):
                UtcEpoch(bad)
        frames = archive()
        with frames.context():
            with self.assertRaises((ValueError, LeapSecondPolicyError)):
                frames.parse(UtcEpoch('2016-12-30T23:59:60Z'))
            with self.assertRaises(TypeError):
                frames.parse(Time('2026-11-14T12:00:00', scale='tt'))

    def test_leap_seconds_and_monotonic_filter_mapping(self):
        frames = archive()
        before, inserted, after = (UtcEpoch(x) for x in ('2016-12-31T23:59:59Z',
                                                        '2016-12-31T23:59:60Z','2017-01-01T00:00:00Z'))
        self.assertAlmostEqual(frames.elapsed_tai_seconds(before, after), 2, places=9)
        mapping = FilterEpochMapping(before, 100)
        self.assertAlmostEqual(mapping.seconds(inserted, frames), 101, places=9)
        self.assertAlmostEqual(mapping.seconds(after, frames), 102, places=9)
        r, v, _ = frames.transform([7000000, 0, 0], [0, 7500, 0], inserted)
        self.assertTrue(np.all(np.isfinite(np.r_[r, v])))
        record = verification_records()[5]
        service = OrbitPropagator(frames, maximum_tle_age_days=10000)
        with self.assertRaises(LeapSecondPolicyError):
            service.propagate(record, inserted)
        # Even an ordinary UTC day is rejected when it crosses a leap relative
        # to the chosen old element epoch (no arbitrary one-second correction).
        with self.assertRaises(LeapSecondPolicyError):
            service.propagate(record, after)

    def test_missing_eop_predictions_and_leap_expiry_fail_closed(self):
        strict = archive(predictions=False)
        with self.assertRaises(EarthOrientationUnavailable):
            strict.transform([7000000, 0, 0], [0, 7500, 0], EPOCH)
        frames = archive()
        frames._table = frames._table[:10].copy()
        with self.assertRaises(EarthOrientationUnavailable):
            frames.transform([7000000, 0, 0], [0, 7500, 0], EPOCH)
        with self.assertRaises(FileNotFoundError):
            ArchivedTimeFrames(DATA/'missing.all', DATA/'Leap_Second.dat', allow_predictive_eop=False, provenance='test')
        frames = archive()
        with frames.context():
            with self.assertRaises(LeapSecondPolicyError):
                frames.parse(UtcEpoch('2028-01-01T00:00:00Z'))

    def test_archived_time_context_restores_global_state_and_has_no_network(self):
        frames = archive()
        saved = erfa.leap_seconds.get().copy()
        auto = iers.conf.auto_download
        # Reject any network use in the actual propagation path.
        with patch('socket.create_connection', side_effect=AssertionError('offline test attempted network')):
            frames.transform([7000000, 0, 0], [0, 7500, 0], EPOCH)
        self.assertEqual(iers.conf.auto_download, auto)
        assert_allclose(erfa.leap_seconds.get().tolist(), saved.tolist(), atol=0)

    def test_vallado_appendix_C_independent_ITRF_reference(self):
        # AIAA 2006-6753 Rev2 Appendix C, also cited by Astropy's independent
        # test_teme_itrf. Updated archived EOP differs slightly from paper input.
        frames = archive(predictions=False)
        epoch = UtcEpoch('2004-04-06T07:51:28.386Z')
        r, v, _ = frames.transform(np.array([5094.18016210, 6127.64465050, 6380.34453270])*1000,
                                   np.array([-4.746131487, 0.785818041, 5.531931288])*1000, epoch)
        expected_r = np.array([-1033.479383, 7901.2952740, 6380.35659580])*1000
        expected_v = np.array([-3.225636520, -2.872451450, 5.531924446])*1000
        assert_allclose(r, expected_r, atol=0.5, rtol=0)
        assert_allclose(v, expected_v, atol=0.01, rtol=0)
        print(f'\nVallado Appendix C max component ITRS error={np.max(np.abs(r-expected_r)):.6g} m, {np.max(np.abs(v-expected_v)):.6g} m/s')

    def test_frame_velocity_finite_difference_and_rotating_velocity_failure(self):
        frames = archive()
        r, v = np.array([7000000.0, -200000, 300000]), np.array([200.0, 7400, -500])
        r_fixed, v_fixed, _ = frames.transform(r, v, EPOCH)
        maximum = 0.0
        for dt in (0.1, 0.01):
            plus = frames.transform(r+v*dt, v, epoch_plus(EPOCH, dt, frames))[0]
            minus = frames.transform(r-v*dt, v, epoch_plus(EPOCH, -dt, frames))[0]
            fd = (plus-minus)/(2*dt)
            maximum = max(maximum, np.max(np.abs(fd-v_fixed)))
            assert_allclose(fd, v_fixed, atol=0.002, rtol=0)
        # Rotation-only velocity cannot include the frame-rate term. Get R*v
        # independently by transforming v as a position vector (linearity).
        rotated_velocity = frames.transform(v, np.zeros(3), EPOCH)[0]
        self.assertGreater(np.linalg.norm(v_fixed-rotated_velocity), 400)
        print(f'\nFrame-only position finite-difference velocity error <= {maximum:.6g} m/s; omitted rotation-rate term={np.linalg.norm(v_fixed-rotated_velocity):.6g} m/s')


class PropagationAndVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = archive()
        cls.service = OrbitPropagator(cls.frames, maximum_tle_age_days=3)
        cls.iridium = load_tles(DATA/'iridium_next.tle', source='CelesTrak archive')
        cls.orbcomm = load_tles(DATA/'orbcomm.tle', source='CelesTrak archive')

    def test_iridium_orbcomm_SI_age_cache_and_exact_epoch_behavior(self):
        results = self.service.propagate_many([self.iridium[0], self.orbcomm[0]], EPOCH)
        for record, result in zip((self.iridium[0], self.orbcomm[0]), results):
            self.assertGreater(np.linalg.norm(result.position_e_m), 6e6)
            self.assertLess(np.linalg.norm(result.position_e_m), 8e6)
            self.assertGreater(np.linalg.norm(result.velocity_e_mps), 6000)
            self.assertGreater(result.tle_age_days, 0)
            self.assertTrue(result.eop_diagnostics['predictive_eop'])
            self.assertIn('NOT quantified', result.accuracy_status)
            cached = self.service.propagate(record, EPOCH)
            self.assertIs(cached, result)
            with self.assertRaises(ValueError):
                result.position_e_m[0] = 0
            different = self.service.propagate(record, epoch_plus(EPOCH, 0.001, self.frames))
            self.assertGreater(np.linalg.norm(different.position_e_m-result.position_e_m), 1)
            direct = OrbitPropagator(self.frames, maximum_tle_age_days=3, cache_size=0).propagate(record, EPOCH)
            assert_allclose(direct.position_e_m, result.position_e_m, atol=0)
            assert_allclose(direct.velocity_e_mps, result.velocity_e_mps, atol=0)

    def test_real_orbit_ecef_velocity_finite_differences(self):
        maximum = 0
        for record in (self.iridium[0], self.orbcomm[0]):
            reference = self.service.propagate(record, EPOCH)
            for dt in (0.1, 0.03):
                plus = self.service.propagate(record, epoch_plus(EPOCH, dt, self.frames))
                minus = self.service.propagate(record, epoch_plus(EPOCH, -dt, self.frames))
                fd = (plus.position_e_m-minus.position_e_m)/(2*dt)
                maximum = max(maximum, np.max(np.abs(fd-reference.velocity_e_mps)))
                assert_allclose(fd, reference.velocity_e_mps, atol=0.03, rtol=0)
        print(f'\nActual propagated-position finite-difference velocity max component discrepancy={maximum:.6g} m/s')

    def test_visibility_geometric_reference_and_real_constellation_counts(self):
        receiver = geodetic_to_ecef(np.deg2rad(45), np.deg2rad(-93), 250)
        for label, records in (('Iridium NEXT', self.iridium), ('ORBCOMM', self.orbcomm)):
            predictions = self.service.propagate_many(records, EPOCH)
            visible = []
            for prediction in predictions:
                result = elevation(prediction, receiver, minimum_elevation_rad=np.deg2rad(5))
                if result.visible:
                    visible.append((prediction.norad_id, round(np.rad2deg(result.elevation_rad), 3)))
            print(f'\n{label} at {EPOCH.isot}, site 45N 93W h=250m, geometric mask=5deg: {len(visible)}/{len(records)} visible; IDs/elevation_deg={visible}')
            self.assertGreater(len(predictions), 0)
        # Independent Astropy topocentric AltAz, with explicit geocentric
        # subtraction (not a direct geocentric transform with aberration).
        prediction = self.service.propagate(self.iridium[0], EPOCH)
        expected = elevation(prediction, receiver, minimum_elevation_rad=0)
        with self.frames.context():
            t = self.frames.parse(EPOCH)
            site = EarthLocation.from_geocentric(*receiver, unit=u.m)
            topo = ITRS(CartesianRepresentation((prediction.position_e_m-receiver)*u.m), obstime=t, location=site)
            aa = topo.transform_to(AltAz(obstime=t, location=site, pressure=0*u.hPa))
            self.assertAlmostEqual(aa.alt.to_value(u.rad), expected.elevation_rad, places=10)
            self.assertAlmostEqual(aa.az.to_value(u.rad), expected.azimuth_rad, places=10)

    def test_adapter_NORAD_frequency_and_filter_epoch_contracts(self):
        prediction = self.service.propagate(self.iridium[0], EPOCH)
        mapping = FilterEpochMapping(EPOCH, 50)
        carrier = CarrierAssignment(prediction.norad_id, 'Iridium candidate', 1e9, 0, 'synthetic-tx',
                                     'hypothetical test carrier; not an actual RF allocation', True)
        sat = self.service.to_satellite_state(prediction, carrier, mapping,
                                             orbit_uncertainty_policy='conditional synthetic truth; orbit covariance unknown in reality')
        self.assertEqual(sat.timestamp_s, 50)
        self.assertIn('RF association NOT confirmed', sat.provenance)
        self.assertIn('uncertainty', sat.provenance)
        state = OscillatorState.from_navigation(NominalState(ORIGIN, [0]*3, [1, 0, 0, 0]), 1e-7, 0)
        model = DopplerModel([sat], timestamp_s=50, lever_arm_b_m=[0]*3)
        self.assertTrue(np.all(np.isfinite(model.predict(state).value)))
        with self.assertRaises(ValueError):
            self.service.to_satellite_state(prediction, replace(carrier, norad_id=25118), mapping, orbit_uncertainty_policy='test')


ORIGIN = geodetic_to_ecef(np.deg2rad(45), np.deg2rad(-93), 250)


class PropagatedDopplerExperiment(unittest.TestCase):
    def test_noisy_doppler_from_real_trajectories_and_clock_filter(self):
        frames, records = archive(), load_tles(DATA/'iridium_next.tle', source='CelesTrak archive')
        service = OrbitPropagator(frames, maximum_tle_age_days=3)
        predictions = service.propagate_many(records, EPOCH)
        candidates = sorted(zip(records, predictions), key=lambda pair: elevation(pair[1], ORIGIN, minimum_elevation_rad=0).elevation_rad,
                             reverse=True)
        chosen = [r for r, p in candidates if elevation(p, ORIGIN, minimum_elevation_rad=0).visible][:4]
        self.assertGreaterEqual(len(chosen), 4)
        mapping = FilterEpochMapping(EPOCH, 0)
        assignments = [CarrierAssignment(r.norad_id, 'Iridium orbit, synthetic carrier', 0.9e9+0.05e9*i, 0,
                                          f'test-tx-{r.norad_id}', 'hypothetical test frequency, not actual RF', True)
                       for i, r in enumerate(chosen)]
        velocity = np.array([5.0, -1.0, 0.2])
        state = OscillatorState.from_navigation(NominalState(ORIGIN, velocity+[0.2, -0.1, 0.1], [1, 0, 0, 0]), 0, 0)
        p = np.diag([4.0]*3+[0.2]*3+[1e-6]*3+[1e-8]*3+[1e-10]*3+[1e-12, 1e-16])
        up = ORIGIN/np.linalg.norm(ORIGIN)
        pressure_model = BarometerModel(PressureReference(100000, 1, ORIGIN, up, 250, 'synthetic local datum', 1000,
                                                          'synthetic independent pressure reference'), PressureChecks(50000, 110000))
        tracker = BarometerTracker(pressure_model, p, timestamp_s=0)
        doppler = DopplerTracker(tracker, [a.transmitter_key for a in assignments], np.eye(4)*1e-20)
        process = ProcessNoise(*[NoiseDensity(v, unit) for v, unit in zip((0.001, 1e-5, 1e-6, 1e-8),
                               (ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT))])
        noise = FrequencyNoise(process, 1e-11, 1e-12, '1/sqrt(s)', '1/s/sqrt(s)')
        rng, earth, accepted, max_truth_model_difference = np.random.default_rng(6006), EarthModel(), 0, 0.0
        for i in range(1, 11):
            time = i*0.2
            midpoint = ORIGIN+velocity*(time-0.1)
            imu = ImuSample(-earth.effective_gravity(midpoint)+2*np.cross(earth.omega_e, velocity), earth.omega_e)
            predicted = predict_with_covariance(state, p, imu, 0.2, noise)
            tracker.transport_prediction(predicted, 0.2)
            state, p = predicted.state, predicted.covariance
            epoch = epoch_plus(EPOCH, time, frames)
            orbits = service.propagate_many(chosen, epoch)
            satellites = tuple(service.to_satellite_state(orb, assignment, mapping,
                               orbit_uncertainty_policy='conditional synthetic experiment; no real orbit accuracy claim')
                               for orb, assignment in zip(orbits, assignments))
            # Independent truth from finite differences of real propagated
            # range, not production h or SGP4 velocity, then synthetic clock/noise.
            dt, truth_values = 0.03, []
            for record, assignment in zip(chosen, assignments):
                plus = service.propagate(record, epoch_plus(epoch, dt, frames))
                minus = service.propagate(record, epoch_plus(epoch, -dt, frames))
                range_plus = np.linalg.norm(plus.position_e_m-(ORIGIN+velocity*(time+dt)))
                range_minus = np.linalg.norm(minus.position_e_m-(ORIGIN+velocity*(time-dt)))
                rate = (range_plus-range_minus)/(2*dt)
                truth_values.append(-assignment.carrier_hz/SPEED_OF_LIGHT_MPS*rate-assignment.carrier_hz*(1e-7+2e-9*time))
            truth = OscillatorState.from_navigation(NominalState(ORIGIN+velocity*time, velocity, [1, 0, 0, 0]), 1e-7+2e-9*time, 2e-9)
            model = DopplerModel(satellites, timestamp_s=time, lever_arm_b_m=[0]*3)
            max_truth_model_difference = max(max_truth_model_difference, np.max(np.abs(np.array(truth_values)-model.predict(truth).value)))
            metadata = [Acquisition('synthetic-carrier:'+str(r.norad_id), 'real-orbit-test', str(i), time, True) for r in chosen]
            batch = prepare_batch(satellites, metadata, np.array(truth_values)+rng.normal(0, 0.2, 4), np.eye(4)*0.04, unit='Hz')
            corrected = doppler.update(state, p, batch, model, state_time_s=time)
            accepted += int(corrected.accepted)
            state, p = corrected.state, corrected.covariance
        self.assertEqual(accepted, 10)
        self.assertLess(abs(state.frequency_offset-(1e-7+2e-9*time)), 1e-8)
        self.assertLess(max_truth_model_difference, 0.1)
        print(f'\nReal archived Iridium trajectory / hypothetical carrier experiment: accepted={accepted}/10; '
              f'frequency-offset error={abs(state.frequency_offset-(1e-7+2e-9*time)):.6g}; '
              f'finite-range-difference vs analytic Doppler max={max_truth_model_difference:.6g} Hz; '
              f'position error={np.linalg.norm(state.position_e-(ORIGIN+velocity*time)):.6g} m (conditional synthetic result only)')


if __name__ == '__main__':
    unittest.main()
