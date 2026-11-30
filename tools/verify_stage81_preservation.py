"""Verify all original source/data hashes and record new acquisition sources."""
import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def main():
    output=ROOT/'docs/stage81_v1';before=json.loads((output/'preservation_before.json').read_text())
    matches={name:digest(ROOT/name)==old for name,old in before.items()}
    repo=ROOT/'firmware/HoneywellAcquisition'
    commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip()
    build=json.loads((output/'compile_release/build_manifest.json').read_text())
    compiled={name:digest(repo/name)==old for name,old in build['sources'].items()}
    paths=[p for p in repo.iterdir() if p.is_file()]+[ROOT/name for name in ['HARDWARE_ACQUISITION.md',
        'src/honeywell_nav/acquisition_protocol.py','src/honeywell_nav/acquisition_logger.py',
        'src/honeywell_nav/acquisition_admission.py','src/honeywell_nav/sensor_calibration.py',
        'tools/log_acquisition.py','tools/build_acquisition_firmware.py','tools/calibrate_acquisition.py',
        'tools/analyze_acquisition.py','tools/verify_acquisition_contract.py','tools/validate_acquisition_workflow.py',
        'tests/test_hardware_acquisition.py','tools/verify_stage81_preservation.py']]
    result=dict(original_hash_matches=matches,all_original_files_unchanged=all(matches.values()),original_files=len(matches),
        firmware_commit=commit,firmware_working_tree_clean=not dirty,build_id=build['build_id'],
        compiled_sources_match_working_tree=all(compiled.values()),compile_success=build['returncode']==0,
        new_source_sha256={str(p.relative_to(ROOT)):digest(p) for p in paths},
        device_connected_or_flashed=False)
    with (output/'preservation_after.json').open('x') as f:json.dump(result,f,indent=2)
    print('Original files unchanged:',result['all_original_files_unchanged'],len(matches),'compile matches',all(compiled.values()),'firmware clean',not dirty)
    if not all(matches.values()) or not all(compiled.values()) or dirty:raise RuntimeError('preservation/version check failed')
if __name__=='__main__':main()
