"""Stream hashes of original recordings and verify preserved Stage 7 evidence."""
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
    before=json.loads((ROOT/'docs/navigation_validation_v2/raw_preservation.json').read_text());files={}
    for key,record in before['files'].items():
        path=ROOT/record['path'];value=digest(path)
        files[key]={'path':record['path'],'size_bytes':path.stat().st_size,'sha256':value,
            'matches_previous_sha256':value==record['sha256'],'hash_scope':'complete file, 1MiB streaming blocks, read only'}
    old=json.loads((ROOT/'docs/navigation_validation_v2/artifact_manifest.json').read_text())['artifacts_and_sources']
    preserved={};changed={}
    for path,record in old.items():
        value=digest(ROOT/path)
        if value==record['sha256']:preserved[path]=value
        else:changed[path]={'before':record['sha256'],'after':value}
    expected={str(Path(x)) for x in ['src/honeywell_nav/simulation/experiment.py','src/honeywell_nav/orbits/propagation.py','src/honeywell_nav/orbits/time_frames.py']}
    unexpected=set(changed)-expected
    result={'raw_files':files,'all_raw_hashes_match':all(x['matches_previous_sha256'] for x in files.values()),
        'preserved_Stage7_artifacts_and_sources':preserved,'authorized_source_changes':changed,'unexpected_changes':sorted(unexpected)}
    with (ROOT/'docs/stage71_v1/preservation.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
    print('raw matches',result['all_raw_hashes_match'],'preserved Stage7 files',len(preserved),'authorized changed sources',list(changed),'unexpected',sorted(unexpected))
    if not result['all_raw_hashes_match'] or unexpected:raise RuntimeError('preservation check failed')


if __name__=='__main__':main()
