"""Verify Stage 8 never modified original recordings, sketches or navigation."""
from pathlib import Path
import json
import hashlib
ROOT=Path(__file__).resolve().parents[1]


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def main():
    base=ROOT/'docs/stage8_v1'
    before=json.loads((base/'preservation_before.json').read_text())
    files={}
    for name,record in before.items():
        digest=sha256(ROOT/name)
        files[name]=dict(sha256=digest,bytes=(ROOT/name).stat().st_size,matches_before=digest==record['sha256'])
    sources=['src/honeywell_nav/recorded_sensors.py','src/honeywell_nav/sensor_replay.py',
        'tools/audit_real_sensors.py','tools/replay_real_sensors.py','tools/validate_real_sensor_pipeline.py',
        'tools/verify_stage8_preservation.py','tests/test_real_sensor_integration.py','REAL_SENSOR_INTEGRATION.md']
    result=dict(original_files=files,all_original_files_unchanged=all(r['matches_before'] for r in files.values()),
        original_file_count=len(files),new_source_sha256={name:sha256(ROOT/name) for name in sources},
        assessment_repeated_byte_identically=sha256(ROOT/'docs/stage8_audit_final/assessment.json')==sha256(ROOT/'docs/stage8_audit_repeat/assessment.json'))
    with (base/'preservation_after.json').open('x') as f:json.dump(result,f,indent=2)
    print('original files preserved',result['all_original_files_unchanged'],len(files),
          'audit byte reproducible',result['assessment_repeated_byte_identically'],flush=True)
    if not result['all_original_files_unchanged'] or not result['assessment_repeated_byte_identically']:
        raise RuntimeError('preservation/reproducibility failed')


if __name__=='__main__':main()
