"""IRA coordinate origin, warning ownership and conditional association tests."""
import csv
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for name in ('tools','src','.audit_dependencies'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from audit_ira_coordinate_identity import signed12,header_fields,geodetic_km,coordinate_kind,packet_from_row
from honeywell_nav.frames import geodetic_to_ecef

OUT=ROOT/'docs/stage96_identity_release'


class IraCoordinateIdentityTests(unittest.TestCase):
    def test_signed_twelve_bit_coordinate_semantics(self):
        for value in [-2048,-837,-82,-1,0,1577,2047]:
            self.assertEqual(signed12(format(value%4096,'012b')),value)
        with self.assertRaises(ValueError):signed12('1'*11)

    def test_header_bit_offsets_and_unsigned_identifiers(self):
        bits=format(71,'07b')+format(38,'06b')+''.join(format(x%4096,'012b') for x in [-82,-837,1577])+'0'*14
        sid,beam,xyz=header_fields(bits)
        self.assertEqual((sid,beam),(71,38));self.assertEqual(xyz,[-82,-837,1577])

    def test_geodetic_display_is_not_toolkit_altitude(self):
        xyz=geodetic_to_ecef(*np.deg2rad([45,-93]),250)/1000
        lat,lon,h=geodetic_km(xyz)
        self.assertAlmostEqual(lat,45,places=8);self.assertAlmostEqual(lon,-93,places=8);self.assertAlmostEqual(h,.25,places=6)
        self.assertGreater(abs((np.linalg.norm(xyz)-6378+23)-h),1)
        self.assertEqual(coordinate_kind(h),'spot_beam_ground_candidate')
        self.assertEqual(coordinate_kind(790),'spacecraft_candidate')
        self.assertEqual(coordinate_kind(50),'unknown_coordinate_role')

    def test_raw_bits_reproduce_screenshot_spacecraft_triples(self):
        expected={('five_minute',71):[-82,-837,1577],('five_minute',67):[-271,-1476,972],
                  ('ten_minute',65):[-488,-1234,1198],('ten_minute',72):[-406,-1173,1286],('ten_minute',99):[275,-1420,1051]}
        for (session,sid),xyz in expected.items():
            path=ROOT/('docs/independent_iridium/run_v2/observations.jsonl' if session=='five_minute' else 'docs/stage96/ten_minute_recovery/observations.jsonl')
            rows=[json.loads(s) for s in path.read_text().splitlines()]
            row=next(r for r in rows if r.get('decoded',{}).get('internal_satellite_id')==sid and r['decoded'].get('ra_position_units4km')==xyz)
            packet,checks=packet_from_row(row)
            actual_sid,_,actual_xyz=header_fields(packet.bitstream_bch)
            self.assertEqual(actual_sid,sid);self.assertEqual(actual_xyz,xyz)
            self.assertTrue(all(c['syndrome_zero'] and c['even_parity'] for c in checks))

    def test_payload_warnings_are_retained_separately(self):
        records=[json.loads(s) for s in (OUT/'coordinate_records.jsonl').read_text().splitlines()]
        cut=[r for r in records if r['payload_BCH_cut']]
        self.assertTrue(cut);self.assertTrue(all('BCH_payload_cut' in r['warnings'] for r in cut))
        self.assertTrue(any(r['raw_header_BCH_and_parity_valid'] for r in cut))
        self.assertTrue(any('{TRUNCATED}' in r['payload_trailer'] for r in records))
        self.assertTrue(all(not r['navigation_admissible'] for r in records))

    def test_ground_coordinates_never_used_as_orbital_positions(self):
        records={r['observation_id']:r for r in [json.loads(s) for s in (OUT/'coordinate_records.jsonl').read_text().splitlines()]}
        with (OUT/'orbit_comparison_points.csv').open(newline='') as f:points=list(csv.DictReader(f))
        self.assertTrue(all(records[p['observation_id']]['diagnostic_position_type']=='spacecraft_candidate' for p in points))

    def test_receiver_free_chronological_orbit_check(self):
        data=json.loads((OUT/'orbit_comparison.json').read_text())
        fit=next(r for r in data if 'training fit' in r['experiment'])
        self.assertEqual((fit['training_points'],fit['heldout_points']),(12,6))
        self.assertAlmostEqual(fit['time_adjustment_s'],42.435,places=2)
        self.assertLess(fit['heldout_position_RMS_km'],3)
        self.assertFalse(fit['independent_receiver_location_used']);self.assertFalse(fit['independent_UTC_verified'])

    def test_no_named_object_map_converted_to_protocol_map(self):
        data=json.loads((OUT/'archived_named_spacecraft_map.json').read_text())
        self.assertEqual(data['observed_protocol_ids_present_as_keys'],[])
        self.assertEqual(data['mapping']['167'],43931)
        summary=json.loads((OUT/'summary.json').read_text())
        self.assertEqual(summary['NORAD_mapping_independently_verified'],[])
        self.assertFalse(summary['multisatellite_blind_positioning_run']);self.assertEqual(summary['production_admitted'],0)


if __name__=='__main__':unittest.main()
