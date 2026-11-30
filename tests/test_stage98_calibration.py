"""Synthetic reference fixtures validate algorithms, not the physical SDR."""
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
ROOT=Path(__file__).resolve().parents[1]
for n in ('tools','src','.audit_dependencies'):sys.path.insert(0,str(ROOT/n))
import numpy as np
from rtlsdr_v3_calibration import fit_reference,apply_reference,fit_anchors,extract_tones,joint_calibration_covariance
from run_stage98_rtlsdr import scan_iq

class Stage98CalibrationTests(unittest.TestCase):
    def fixture(self):
        rows=[];center=1625800000.;scale=1.0000012
        for t in range(0,601,60):
            for x in [-400000.,400000.]:
                rows.append(dict(relative_s=t,nominal_if_hz=x,reference_rf_hz=center+scale*x+200+.1*(t-180),sigma_hz=.1,split='train' if t<=360 else 'validation'))
        return rows,dict(independent_reference=True,reference_evidence='SYNTHETIC UNIT TEST ONLY',capture_sha256='a'*64,center_hz=center,nominal_fs_hz=2400000,sample_continuity_verified=True)
    def test_two_tones_separate_sample_scale_LO_and_drift(self):
        r,m=self.fixture();c=fit_reference(r,m)
        self.assertAlmostEqual(c['sample_rate_error_ppm'],1.2,places=5);self.assertAlmostEqual(c['effective_LO_drift_hz_per_nominal_s'],.1,places=8)
        self.assertLess(c['validation_RMS_hz'],1e-6);self.assertFalse(c['validated_for_navigation'])
    def test_one_tone_cannot_separate_LO_and_sample_scale(self):
        r,m=self.fixture();r=[v for v in r if v['nominal_if_hz']>0]
        with self.assertRaisesRegex(ValueError,'cannot separate'):fit_reference(r,m)
    def test_reference_evidence_required(self):
        r,m=self.fixture();m['independent_reference']=False
        with self.assertRaises(ValueError):fit_reference(r,m)
    def test_continuity_must_be_checked(self):
        r,m=self.fixture();m['sample_continuity_verified']=False
        with self.assertRaises(ValueError):fit_reference(r,m)
    def test_validation_never_fits_parameters(self):
        r,m=self.fixture();a=fit_reference(r,m)
        for v in r:
            if v['split']=='validation':v['reference_rf_hz']+=20
        b=fit_reference(r,m);self.assertEqual(a['sample_scale'],b['sample_scale']);self.assertGreater(b['validation_RMS_hz'],19)
    def test_interleaved_validation_rejected(self):
        r,m=self.fixture();r[0]['split']='validation'
        with self.assertRaises(ValueError):fit_reference(r,m)
    def test_correction_sign_and_correlated_parameter_uncertainty(self):
        r,m=self.fixture();c=fit_reference(r,m);t,rf,cov=apply_reference([180,240],[m['center_hz']+400000]*2,c,'a'*64)
        self.assertAlmostEqual(rf[0],m['center_hz']+400000*1.0000012+200,places=5)
        self.assertLess(t[0],180);self.assertEqual(cov.shape,(2,2));self.assertNotEqual(cov[0,1],0)
    def test_other_capture_or_extrapolation_rejected(self):
        r,m=self.fixture();c=fit_reference(r,m)
        for t,h in [([180],'b'*64),([999],'a'*64)]:
            with self.assertRaises(ValueError):apply_reference(t,[1626200000],c,h)
    def test_marker_clock_recovers_rate_but_not_UTC(self):
        n=np.array([0,24000000,48000000]);y=.01+n/2400002.4
        r=fit_anchors(n,y,[.001]*3,2400000)
        self.assertAlmostEqual(r['actual_fs_hz'],2400002.4,places=5);self.assertFalse(r['independent_UTC_verified'])
    def test_joint_uncertainty_preserves_time_frequency_coupling(self):
        r,m=self.fixture();c=fit_reference(r,m);v=joint_calibration_covariance([180,240],[1626200000]*2,c)
        self.assertEqual(v.shape,(4,4));self.assertNotEqual(v[0,2],0);np.testing.assert_allclose(v,v.T,atol=1e-12)
    def test_no_hardware_calibration_fabricated_in_release(self):
        import csv
        p=ROOT/'docs/stage98';r=json.loads((p/'summary.json').read_text())
        self.assertFalse(r['independent_calibration_available']);self.assertEqual(r['production_admitted'],0)
        with (p/'correction_comparison.csv').open() as f:rows=list(csv.DictReader(f))
        for x in rows:self.assertEqual(x['uncorrected_heldout_RMS_hz'],x['corrected_heldout_RMS_hz'])
    def test_raw_IQ_indicators_do_not_certify_sample_continuity(self):
        raw=bytes([100,125])*40;rows,s=scan_iq(io.BytesIO(raw),block_bytes=40)
        self.assertEqual(s['constant_blocks'],2);self.assertEqual(s['repeated_adjacent_blocks'],1);self.assertIsNone(s['sample_loss_count']);self.assertFalse(s['continuity_verified'])
    def test_truncated_IQ_byte_rejected(self):
        with self.assertRaises(ValueError):scan_iq(io.BytesIO(b'123'))
    def test_tone_extraction_uses_existing_phase_estimator(self):
        fs=2400000;n=240000;t=np.arange(n)/fs
        z=35*np.exp(2j*np.pi*400123*t)+30*np.exp(-2j*np.pi*399876*t)
        raw=np.column_stack((np.real(z)+127.5,np.imag(z)+127.5)).round().astype(np.uint8).tobytes()
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);iq=d/'test.iq';iq.write_bytes(raw);sp=d/'spec.json';sp.write_text(json.dumps(dict(nominal_fs_hz=fs,center_hz=1625800000,window_samples=n,start_complex_samples=[0],reference_rf_hz=[1626200000,1625400000])))
            out=d/'tones.csv';extract_tones(SimpleNamespace(iq=iq,spec=sp,output=out))
            import csv
            with out.open() as f:rows=list(csv.DictReader(f))
            np.testing.assert_allclose([float(r['nominal_if_hz']) for r in rows],[400123,-399876],atol=.1)
            self.assertEqual(rows[0]['sigma_hz'],'');self.assertEqual(rows[0]['split'],'UNASSIGNED')

if __name__=='__main__':unittest.main()
