"""Stage 6 completion: provenance/cache, historical guards and sensitivity checks."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import erfa
import numpy as np
from numpy.testing import assert_allclose
from astropy import units as u

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from honeywell_nav.orbits.tle import TleRecord,load_tles,select_tle,checksum
from honeywell_nav.orbits.propagation import OrbitPropagator
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch,EarthOrientationUnavailable,LeapSecondPolicyError
from honeywell_nav.orbits.validation import (CandidateHypothesis,assess_candidate,
    range_rate_timing_sensitivity,compare_element_sets)
from honeywell_nav.frames import geodetic_to_ecef

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'tests/data/orbits'
NEW=ROOT/'docs/satellite_propagation_validation/additional_iridium_snapshot.tle'
EPOCH=UtcEpoch('2026-11-14T12:00:00Z')


class CompletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames=ArchivedTimeFrames(DATA/'finals2000A.all',DATA/'Leap_Second.dat',
            allow_predictive_eop=True,provenance='existing explicitly archived EOP/leap fixture')
        cls.old=load_tles(DATA/'iridium_next.tle',source='original November CelesTrak archive')
        cls.new=load_tles(NEW,source='additional November CelesTrak archive; not October data')
        cls.record=next(r for r in cls.old if r.norad_id==43931)
        cls.receiver=geodetic_to_ecef(np.deg2rad(44.987777),np.deg2rad(-93.234399),250)

    def service(self,**kwargs):
        return OrbitPropagator(self.frames,maximum_tle_age_days=3,**kwargs)

    def test_satrec_initialized_once_for_multiple_epochs(self):
        satellite=self.record.satrec()
        with patch.object(TleRecord,'satrec',return_value=satellite) as constructor:
            service=self.service()
            service.teme(self.record,EPOCH)
            service.teme(self.record,self.frames.shift_utc(EPOCH,1))
        self.assertEqual(constructor.call_count,1)

    def test_cache_keeps_element_source_and_name_provenance(self):
        service=self.service()
        a=service.propagate(self.record,EPOCH)
        changed=replace(self.record,name='explicit alternative display name',source='independent copy provenance')
        b=service.propagate(changed,EPOCH)
        self.assertEqual(b.name,changed.name)
        self.assertEqual(b.tle_source,changed.source)
        self.assertIsNot(a,b)
        assert_allclose(a.position_e_m,b.position_e_m,atol=0,rtol=0)
        self.assertIs(service.propagate(changed,EPOCH),b)

    def test_cache_bounds_and_revalidation(self):
        with self.assertRaises(ValueError):self.service(cache_size=True)
        service=self.service(cache_size=1)
        service.propagate(self.record,EPOCH)
        service.propagate(self.record,self.frames.shift_utc(EPOCH,1))
        self.assertEqual(len(service._cache),1)
        service.propagate(self.record,EPOCH)
        self.assertEqual(service.cache_misses,3)
        frames=ArchivedTimeFrames(DATA/'finals2000A.all',DATA/'Leap_Second.dat',allow_predictive_eop=True,provenance='test')
        service=OrbitPropagator(frames,maximum_tle_age_days=3)
        service.propagate(self.record,EPOCH)
        frames.allow_predictions=False
        with self.assertRaises(EarthOrientationUnavailable):service.propagate(self.record,EPOCH)

    def test_combined_archives_conflict_at_same_epoch_rejected(self):
        line=self.record.line2
        altered=line[:43]+f'{(float(line[43:51])+.01)%360:8.4f}'+line[51:68]
        altered+=str(checksum(altered))
        other=TleRecord.parse(self.record.name,self.record.line1,altered,source='conflicting archive')
        with self.assertRaises(ValueError):select_tle([self.record,other],43931,EPOCH,self.frames)
        self.assertEqual(select_tle([self.record,self.record],43931,EPOCH,self.frames),self.record)
        with self.assertRaises(TypeError):select_tle(self.old,43931,EPOCH,self.frames,allow_future_tle=1)
        with self.assertRaises(TypeError):select_tle([object()],43931,EPOCH,self.frames)

    def test_explicit_SI_shift_and_leap_labels(self):
        start=UtcEpoch('2016-12-31T23:59:59Z')
        self.assertTrue(self.frames.shift_utc(start,1).isot.startswith('2016-12-31T23:59:60.'))
        self.assertTrue(self.frames.shift_utc(start,2).isot.startswith('2017-01-01T00:00:00.'))
        for bad in [True,float('nan'),float('inf'),[1]]:
            with self.assertRaises(ValueError):self.frames.shift_utc(EPOCH,bad)
        with self.assertRaises(LeapSecondPolicyError):self.frames.shift_utc(EPOCH,1e9)

    def test_october_future_elements_never_propagated(self):
        service=self.service()
        h=CandidateHypothesis('minute-note start, conditional CDT',43931,
            UtcEpoch('2026-10-30T23:59:00Z'),'acquisition notes, not hardware UTC')
        with patch.object(service,'propagate',side_effect=AssertionError('must not propagate substitute')) as call:
            result=assess_candidate(self.old,h,service)
        self.assertEqual(result['status'],'blocked_only_future_elements')
        self.assertIsNone(result['prediction'])
        self.assertFalse(result['RF_association_confirmed'])
        call.assert_not_called()
        self.assertTrue(all(e['signed_age_days'] < -13 for e in result['available_elements']))
        missing=assess_candidate(self.old,replace(h,norad_id=99999),service)
        self.assertEqual(missing['status'],'blocked_missing_catalog_elements')

    def test_candidate_age_gate_and_unconfirmed_success(self):
        result=assess_candidate(self.old,CandidateHypothesis('explicit validation epoch',43931,EPOCH,
            'nonhistorical component test'),self.service())
        self.assertEqual(result['status'],'candidate_orbit_only')
        self.assertFalse(result['RF_association_confirmed'])
        stale=assess_candidate(self.old,CandidateHypothesis('age-gate test',43931,
            self.frames.shift_utc(self.record.epoch_utc,4*86400),'no orbital extrapolation fallback'),self.service())
        self.assertEqual(stale['status'],'blocked_tle_age_policy')

    def test_hypothesis_metadata_mandatory(self):
        for args in [('',43931,EPOCH,'source'),('label',True,EPOCH,'source'),
                     ('label',43931,'2026-11-14','source'),('label',43931,EPOCH,'')]:
            with self.assertRaises((TypeError,ValueError)):CandidateHypothesis(*args)

    def test_range_rate_timing_derivative_refinement(self):
        service=self.service()
        a=range_rate_timing_sensitivity(service,self.record,EPOCH,self.receiver,step_s=.2)
        b=range_rate_timing_sensitivity(service,self.record,EPOCH,self.receiver,step_s=.1)
        self.assertAlmostEqual(a['range_rate_time_derivative_mps2'],b['range_rate_time_derivative_mps2'],delta=.002)
        self.assertLess(b['ecef_velocity_fd_max_component_discrepancy_mps'],.03)
        self.assertAlmostEqual(a['geometric_fractional_frequency_shift'],-a['range_rate_mps']/299792458)
        for dt in [0,-1,float('nan')]:
            with self.assertRaises(ValueError):range_rate_timing_sensitivity(service,self.record,EPOCH,self.receiver,step_s=dt)

    def test_real_distinct_element_disagreement_and_catalog_guard(self):
        other=next(r for r in self.new if r.norad_id==43931)
        common=self.frames.shift_utc(max((self.record,other),key=lambda r:r.epoch_utc.isot).epoch_utc,3600)
        result=compare_element_sets(self.service(),self.record,other,common,self.receiver)
        self.assertGreater(result['position_disagreement_m'],0)
        self.assertGreater(result['first_signed_age_days'],result['second_signed_age_days'])
        self.assertIn('no independent orbit truth',result['meaning'])
        with self.assertRaises(ValueError):compare_element_sets(self.service(),self.record,self.old[0],common,self.receiver)
        with self.assertRaises(ValueError):compare_element_sets(self.service(),self.record,self.record,common,self.receiver)

    def test_independent_GMST_polar_matrix_and_transport_velocity(self):
        r=np.array([7100000.,-200000.,300000.]);v=np.array([200.,7400.,-500.])
        actual_r,actual_v,d=self.frames.transform(r,v,EPOCH)
        with self.frames.context():
            t=self.frames.parse(EPOCH);t.delta_ut1_utc=d['ut1_minus_utc_s']
            theta=erfa.gmst82(t.ut1.jd1,t.ut1.jd2)
        c,s=np.cos(theta),np.sin(theta)
        spin=np.array([[c,s,0],[-s,c,0],[0,0,1]])
        polar=erfa.pom00(d['polar_motion_x_rad'],d['polar_motion_y_rad'],0)
        r_pef=spin@r
        expected_r=polar@r_pef
        expected_v=polar@(spin@v-np.cross([0,0,7.29211514670698e-5],r_pef))
        assert_allclose(actual_r,expected_r,atol=1e-7,rtol=0)
        assert_allclose(actual_v,expected_v,atol=.003,rtol=0)


if __name__=='__main__':unittest.main()
