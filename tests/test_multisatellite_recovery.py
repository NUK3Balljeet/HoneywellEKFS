"""Stage9.6 real source, protocol recovery and continued admission refusal."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for name in ('tools','.audit_dependencies','src'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from assess_multisatellite_recovery import strict,admission_reasons,nuisance_design
from recover_additional_iridium import source_stream,compact,unique_packets
from extract_independent_iridium import Settings,analyze
from audit_multisatellite_archive import locate

OUT=ROOT/'docs/stage96'


class MultisatelliteRecoveryTests(unittest.TestCase):
    def test_actual_folder_and_complete_inventory(self):
        self.assertEqual(locate(ROOT),ROOT/'SattliteRAWDATA/SATDATA')
        with (OUT/'archive_audit/inventory.csv').open(newline='') as f:rows=list(csv.DictReader(f))
        files=[r for r in rows if r['kind']=='file' and r['source'].startswith('SattliteRAWDATA')]
        self.assertEqual(len(files),4)
        duplicates=json.loads((OUT/'archive_audit/duplicates.json').read_text())
        self.assertEqual(len(duplicates),3)
        self.assertTrue(any(r['bytes']==144000000 for r in duplicates))

    def test_new_ten_minute_protocol_counts_and_source_binding(self):
        rows=[json.loads(s) for s in (OUT/'ten_minute_recovery/frequency_observations.jsonl').read_text().splitlines()]
        chosen=[r for r in rows if strict(r)]
        self.assertEqual(len(chosen),31)
        self.assertEqual({sid:sum(r['internal_satellite_id']==sid for r in chosen) for sid in [65,72,99]}, {65:15,72:9,99:7})
        expected='48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae'
        self.assertTrue(all(r['source_sha256']==expected and expected in r['observation_id'] for r in chosen))
        self.assertTrue(all(r['norad_id'] is None and r['utc'] is None and not r['navigation_admissible'] for r in chosen))

    def test_real_bounded_redecode_each_additional_id(self):
        for directory,path,ids in [('ten_minute_recovery',ROOT/'capture_ira_10min-002.iq',[65,72,99]),
                                   ('unknown_short_recovery',ROOT/'SattliteRAWDATA/SATDATA/Data/capture_ira.iq',[43])]:
            rows=[json.loads(s) for s in (OUT/directory/'observations.jsonl').read_text().splitlines()]
            for sid in ids:
                original=next(r for r in rows if r.get('decoded',{}).get('protocol_identity_validated') and r['decoded']['internal_satellite_id']==sid)
                start=original['window_start_complex_sample'];count=min(72000,path.stat().st_size//2-start)
                with path.open('rb') as f:f.seek(start*2);raw=f.read(count*2)
                self.assertEqual(hashlib.sha256(raw).hexdigest(),original['window_sha256'])
                detection={k:original[k] for k in ['detection_start_sample','detection_end_sample','coarse_baseband_hz','frames','maximum_peak_to_noise_ratio']}
                replay=analyze(raw,start,detection,Settings())
                self.assertTrue(replay['decoded']['protocol_identity_validated'])
                self.assertEqual(replay['decoded']['internal_satellite_id'],sid)
                self.assertAlmostEqual(replay['received_rf_hypothesis_hz'],original['received_rf_hypothesis_hz'],places=5)

    def test_five_minute_is_preserved_not_mislabeled_ten_minute(self):
        summary=json.loads((OUT/'assessment/summary.json').read_text())
        self.assertEqual(summary['source_observation_sha256']['five_minute'],'3c7fb14d66dc051c4a523760e193927cbb19258926b41264badaec5b01e3dcaf')
        self.assertFalse(summary['sessions_linked'])
        self.assertEqual(summary['strict_packet_count'],80)

    def test_frequency_nuisance_rank_preserves_exact_clock_tx_null(self):
        with (OUT/'assessment/satellite_observations.csv').open() as f:rows=list(csv.DictReader(f))
        selected=[dict(relative_time_hypothesis_s=float(r['relative_time_hypothesis_s']),internal_satellite_id=int(r['internal_satellite_id'])) for r in rows if r['session']=='ten_minute']
        report=nuisance_design(selected)
        self.assertEqual(report['dimension'],5);self.assertEqual(report['rank'],4)
        self.assertLess(report['singular_values'][-1],1e-10)

    def test_fitted_or_assumed_ids_and_times_do_not_admit(self):
        row=dict(norad_id=43931,utc='2026-10-31T00:41:06.203Z',frequency_sigma_hz=6.65,
                 protocol_identity_validated=True,valid_frequency_consistency=True,autocorrelation_crosscheck_pass=True)
        reasons=admission_reasons(row)
        self.assertEqual(len(reasons),5)
        self.assertTrue(any('mapping' in x for x in reasons));self.assertTrue(any('UTC' in x for x in reasons))

    def test_output_refuses_unsupported_position_observability(self):
        s=json.loads((OUT/'assessment/summary.json').read_text())
        self.assertEqual(s['independently_identified_NORAD_count'],0)
        self.assertFalse(s['blind_multistart_run']);self.assertIsNone(s['position_estimate'])
        self.assertIsNone(s['position_Jacobian_rank']);self.assertIsNone(s['position_covariance'])
        self.assertEqual(s['navigation_admitted_count'],0)

    def test_unknown_short_capture_stays_undated(self):
        s=json.loads((OUT/'unknown_short_recovery/summary.json').read_text())
        self.assertEqual(s['duration_hypothesis_s'],30)
        self.assertEqual(s['strict_frequency_protocol_counts'],{'43':12})
        self.assertIsNone(s['verified_UTC']);self.assertIsNone(s['verified_norad_mapping'])

    def test_duplicate_integration_does_not_add_geometry(self):
        row=dict(observation_id='a',frame_uw_start_complex_sample=1000,received_rf_hypothesis_hz=1626270000,
            decoded=dict(protocol_identity_validated=True,internal_satellite_id=65))
        second=dict(row,observation_id='b',frame_uw_start_complex_sample=1010)
        unique,duplicates=unique_packets([row,second])
        self.assertEqual(len(unique),1);self.assertEqual(duplicates,{'b':'a'})


if __name__=='__main__':unittest.main()
