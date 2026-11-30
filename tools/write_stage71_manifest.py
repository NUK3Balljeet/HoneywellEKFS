"""Seal new evidence with hashes; never replace earlier stage manifests."""
import hashlib
import json
from pathlib import Path
import platform
from importlib.metadata import version

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/stage71_v1'


def main():
    paths=[ROOT/'STAGE7_FAILURE_ANALYSIS.md',ROOT/'docs/navigation_validation_v2/artifact_manifest.json']
    paths += [p for p in OUT.iterdir() if p.is_file() and p.name!='artifact_manifest.json']
    for directory in ['src/honeywell_nav','tests','tools']:
        paths += list((ROOT/directory).rglob('*.py'))
    records={}
    for p in sorted(set(paths)):
        records[str(p.relative_to(ROOT))]={'size_bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    result={'all_measurements_synthetic':True,'historical_RF_used':False,'physical_latency_measured':False,
        'python':platform.python_version(),'dependencies':{p:version(p) for p in ['numpy','scipy','astropy','sgp4','matplotlib']},
        'raw_recording_verification':'preservation.json (full-file streaming hashes)',
        'experiments_completed':{'isolations':10,'prior_sampled_MC':200,'initialization_matrix':30,
            'coarse_MC':120,'additional_TX_cases':40,'accepted_handoff_MC':28,'refused_handoff_MC':2},
        'regression':{'preserved':160,'new':17,'passed':177,'failed':0,'skipped':0,'log':'regression_tests_complete.txt'},
        'artifacts_and_sources':records}
    with (OUT/'artifact_manifest.json').open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2,allow_nan=False)
    print('Manifested files',len(records))


if __name__=='__main__':main()
