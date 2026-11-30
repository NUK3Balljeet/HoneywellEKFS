"""Stage 8.2 software-only preflight tests; no connected-device assumptions."""
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from bench_preflight import inspect_hex,inspect_release

def record(kind,address,data=b''):
    raw=bytes([len(data),address>>8,address&255,kind])+data
    return ':'+(raw+bytes([-sum(raw)&255])).hex().upper()+'\n'

class BenchReadinessTests(unittest.TestCase):
    def test_archived_release_sources_libraries_tag_and_HEX_match(self):
        result=inspect_release()
        for key in ('build_identity_matches','compile_succeeded','source_hashes_match','library_hashes_match','tag_matches','firmware_tree_clean','within_UNO_application_flash'):
            self.assertTrue(result[key],key)
        self.assertFalse(result['current_physical_firmware_known'])

    def test_HEX_checksum_and_EOF_are_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.hex';p.write_text(record(0,0,b'\x01\x02')+record(1,0))
            self.assertEqual(inspect_hex(p)['data_bytes'],2)
            p.write_text(record(0,0,b'\x01\x02')[:-3]+'00\n'+record(1,0))
            with self.assertRaises(ValueError):inspect_hex(p)
            p.write_text(record(0,0,b'\x01\x02'))
            with self.assertRaises(ValueError):inspect_hex(p)

    def test_overlapping_and_trailing_HEX_records_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.hex'
            for raw in [record(0,0,b'\x01')*2+record(1,0),record(0,0,b'\x01')+record(1,0)+record(0,1,b'\x02')]:
                p.write_text(raw)
                with self.assertRaises(ValueError):inspect_hex(p)

    def test_extended_HEX_address_is_not_mistaken_for_application_flash(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.hex';p.write_text(record(4,0,b'\x00\x01')+record(0,5,b'\x12')+record(1,0))
            self.assertEqual(inspect_hex(p)['highest_address'],65541)

    def test_preflight_has_no_device_open_or_flash_path(self):
        source=(ROOT/'tools/bench_preflight.py').read_text();tree=ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                self.assertNotIn(node.func.attr,('Serial','upload','begin','requestFrom'))
        # Every subprocess in this helper is a bounded, read-only Git query.
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='check_output':
                args=ast.literal_eval(node.args[0].elts[0]);self.assertEqual(args,'git')

if __name__=='__main__':unittest.main()
