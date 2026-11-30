"""Stage 9.6: apply unchanged Stage9.2 waveform pipeline to an explicit IQ source.

No log/figure/orbit positions guide detection. No large IQ file is copied.
Source format/settings remain declared hypotheses, never hardware calibration.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
for name in ('.audit_dependencies','src','tools'):sys.path.insert(0,str(ROOT/name))
from extract_independent_iridium import Settings,detect_stream,requested_windows,analyze,TOOLKIT_SHA


@contextmanager
def source_stream(path, member=None):
    if member:
        with ZipFile(path) as z:
            if z.namelist().count(member)!=1:raise ValueError('unique ZIP member required')
            with z.open(member) as stream:yield stream,z.getinfo(member).file_size
    else:
        with Path(path).open('rb') as stream:yield stream,Path(path).stat().st_size


def compact(row):
    decoded=row.get('decoded',{})
    return dict(observation_id=row['observation_id'],source_sha256=row['source_sha256'],
        prefix_start_complex_sample=row.get('prefix_start_complex_sample'),
        prefix_end_complex_sample=row.get('prefix_end_complex_sample'),
        integration_epoch_complex_sample=row.get('integration_epoch_complex_sample'),
        relative_time_hypothesis_s=row.get('relative_time_hypothesis_s'),
        received_rf_hypothesis_hz=row.get('received_rf_hypothesis_hz'),
        valid_frequency_consistency=row['valid_carrier_estimate'],
        autocorrelation_crosscheck_pass=(abs(row['phase_fit']['frequency_hz']-row['autocorrelation_tone_hz'])<50) if 'phase_fit' in row else False,
        protocol_identity_validated=decoded.get('protocol_identity_validated',False),
        internal_satellite_id=decoded.get('internal_satellite_id'),
        channel_candidates=row.get('channel_candidates',[]),
        total_frequency_sigma_hz=None,norad_id=None,utc=None,navigation_admissible=False)


def unique_packets(rows):
    accepted=[];duplicates={}
    for row in rows:
        if not row.get('decoded',{}).get('protocol_identity_validated'):continue
        prev=next((p for p in accepted if abs(p['frame_uw_start_complex_sample']-row['frame_uw_start_complex_sample'])<=96
            and abs(p['received_rf_hypothesis_hz']-row['received_rf_hypothesis_hz'])<1000),None)
        if prev:duplicates[row['observation_id']]=prev['observation_id']
        else:accepted.append(row)
    return accepted,duplicates


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    settings=Settings();script_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    pipeline_hash=hashlib.sha256((ROOT/'tools/extract_independent_iridium.py').read_bytes()).hexdigest()
    with source_stream(args.input,args.member) as (stream,size):
        detections,fingerprint=detect_stream(stream,settings)
    if size!=2*fingerprint['complex_samples']:raise ValueError('IQ source changed or incomplete scan')
    sha=fingerprint['sha256']
    print(f"Scanned {size} bytes, {len(detections)} detections; SHA256={sha}",flush=True)
    (out/'detections.json').write_text(json.dumps(detections,indent=2))
    requests=[]
    for d in detections:
        start=max(0,d['detection_start_sample']-round(.003*settings.sample_rate_hz))
        count=min(round(.030*settings.sample_rate_hz),size//2-start)
        requests.append((start*2,count*2))
    rows=[]
    with source_stream(args.input,args.member) as (stream,_):
        for i,(raw,d,request) in enumerate(zip(requested_windows(stream,requests),detections,requests)):
            row=analyze(raw,request[0]//2,d,settings)
            row['observation_id']=f"sha256:{sha}:samples:{row.get('prefix_start_complex_sample',d['detection_start_sample'])}-{row.get('prefix_end_complex_sample',d['detection_end_sample'])}"
            row['source_sha256']=sha
            row['shared_receiver_clock_group']='capture:'+sha
            rows.append(row)
            if (i+1)%100==0:print(f'Analyzed {i+1}/{len(detections)} candidates',flush=True)
    unique,duplicates=unique_packets(rows)
    for row in rows:row['duplicate_of']=duplicates.get(row['observation_id'])
    with (out/'observations.jsonl').open('x',encoding='utf-8') as f:
        for row in rows:f.write(json.dumps(row,allow_nan=False)+'\n')
    with (out/'frequency_observations.jsonl').open('x',encoding='utf-8') as f:
        for row in rows:
            if row.get('received_rf_hypothesis_hz') is not None:
                item=compact(row);item['duplicate_of']=row['duplicate_of'];f.write(json.dumps(item,allow_nan=False)+'\n')
    strict=[r for r in unique if r['valid_carrier_estimate'] and abs(r['phase_fit']['frequency_hz']-r['autocorrelation_tone_hz'])<50 and len(r['channel_candidates'])==1]
    summary=dict(schema='honeywell.additional-iridium/1',source_path=str(args.input.resolve()),member=args.member,
        size=size,input=fingerprint,settings=asdict(settings),duration_hypothesis_s=size/(2*settings.sample_rate_hz),
        detector_uses_logs_figures_or_orbits=False,protocol_validated_unique=len(unique),duplicates=duplicates,
        validated_protocol_id_counts=dict(Counter(str(r['decoded']['internal_satellite_id']) for r in unique)),
        strict_frequency_protocol_counts=dict(Counter(str(r['decoded']['internal_satellite_id']) for r in strict)),
        frequency_consistent_count=sum(r['valid_carrier_estimate'] for r in rows),detections=len(detections),
        navigation_admitted_count=0,calibrated_frequency_covariance=None,verified_norad_mapping=None,verified_UTC=None,
        pipeline_sha256=pipeline_hash,wrapper_sha256=script_hash,toolkit_commit=TOOLKIT_SHA)
    (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True)
    p.add_argument('--member');p.add_argument('--output',type=Path,required=True);run(p.parse_args())
