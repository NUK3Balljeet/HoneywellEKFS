"""Read-only original-data hashes and prior artifact/source preservation."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    result={}
    raw=json.loads((ROOT/'docs/navigation_validation_v2/raw_preservation.json').read_text())
    result['raw']={record['path']:digest(ROOT/record['path'])==record['sha256'] for record in raw['files'].values()}
    manifest=json.loads((ROOT/'docs/stage71_v1/artifact_manifest.json').read_text())
    print('manifest keys',list(manifest),flush=True)
    preserved=[];changed=[]
    records=manifest.get('artifacts_and_sources',manifest)
    for name,record in records.items():
        if not isinstance(record,dict) or 'sha256' not in record:continue
        if digest(ROOT/name)==record['sha256']:preserved.append(name)
        else:changed.append(Path(name).as_posix())
    result.update(preserved=preserved,changed=changed)
    files=['src/honeywell_nav/attitude_initialization.py','src/honeywell_nav/simulation/experiment.py',
           'tests/test_attitude_initialization.py','tools/evaluate_stage72_initialization.py',
           'tools/evaluate_stage72_handoff.py','tools/verify_stage72_preservation.py']
    result['stage72_source_sha256']={name:digest(ROOT/name) for name in files}
    result['all_raw_match']=all(result['raw'].values())
    with (ROOT/'docs/stage72_preservation_final.json').open('x') as f:json.dump(result,f,indent=2)
    print('raw',result['all_raw_match'],'preserved',len(preserved),'changed',changed)
    if not result['all_raw_match'] or set(changed)-{'src/honeywell_nav/simulation/experiment.py'}:
        raise RuntimeError('unexpected preservation difference')

if __name__=='__main__':main()
