"""Stage9.6 session-separated RF comparison and honest positioning readiness.

No position fit or orbit assignment is constructed from unverified internal IDs.
Rank of the frequency-nuisance design is diagnostic, not position observability.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
for name in ('src','.audit_dependencies','tools'):sys.path.insert(0,str(ROOT/name))
import numpy as np
from honeywell_nav.observability import analyze
from honeywell_nav.orbits.tle import load_tles
from audit_multisatellite_archive import fingerprint,save,table

F0=1626000000+6.5*1000000/24
SESSIONS={
    'five_minute':ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl',
    'ten_minute':ROOT/'docs/stage96/ten_minute_recovery/frequency_observations.jsonl',
    'unknown_short':ROOT/'docs/stage96/unknown_short_recovery/frequency_observations.jsonl'}


def strict(row):
    return (row.get('protocol_identity_validated') is True and row.get('valid_frequency_consistency') is True
            and row.get('autocorrelation_crosscheck_pass') is True and not row.get('duplicate_of')
            and len(row.get('channel_candidates',[]))==1)


def admission_reasons(row):
    # Recovery packets are candidates. Truthy IDs/fitted times never self-certify.
    reasons=[]
    if not row.get('dated_mapping_evidence'):reasons.append('missing_independently_dated_protocol_to_NORAD_mapping')
    if not row.get('independent_UTC_evidence'):reasons.append('missing_independently_recorded_capture_UTC_and_sample_clock')
    if not row.get('historical_orbit_evidence'):reasons.append('missing_applicable_identified_satellite_orbit_and_uncertainty')
    if not row.get('calibrated_frequency_covariance'):reasons.append('missing_calibrated_total_RF_shared_clock_covariance')
    if not row.get('transmitter_prior_evidence'):reasons.append('missing_satellite_specific_transmitter_priors')
    return reasons


def nuisance_design(rows):
    ids=sorted({r['internal_satellite_id'] for r in rows})
    t=np.array([r['relative_time_hypothesis_s'] for r in rows]);tau=t-np.mean(t)
    h=np.column_stack((-np.ones(len(rows)),-tau,*[
        np.array([float(r['internal_satellite_id']==sid) for r in rows]) for sid in ids]))
    scales=np.array([10,.1,*([10]*len(ids))])
    report=analyze([h],[np.eye(h.shape[1])],[np.eye(len(rows))],scales,relative_tolerance=1e-9)
    return dict(columns=['common_receiver_offset_hz','common_receiver_drift_hz_per_s',*['transmitter_'+str(sid)+'_hz' for sid in ids]],
        scales=scales.tolist(),dimension=h.shape[1],rank=report.rank,singular_values=report.singular_values.tolist(),
        interpretation='Frequency-nuisance design only; RX constant equals sum of transmitter constants with opposite sign. No orbit-derived position Jacobian can be justified yet.')


def match_logs(rows,logs):
    matches=[]
    for old in logs:
        if old['internal_id'] in ('','0','None'):continue
        sid=int(old['internal_id']);time=float(old['relative_s']);session=old['session']
        candidates=[r for r in rows if r['session']==session and r['internal_satellite_id']==sid
                    and abs(r['relative_time_hypothesis_s']-time)<.020]
        if not candidates:continue
        r=min(candidates,key=lambda r:abs(r['relative_time_hypothesis_s']-time))
        matches.append(dict(session=session,internal_id=sid,legacy_line=int(old['line']),observation_id=r['observation_id'],
            independent_relative_s=r['relative_time_hypothesis_s'],legacy_relative_s=time,
            waveform_minus_log_s=r['relative_time_hypothesis_s']-time,
            waveform_received_rf_hz=r['received_rf_hypothesis_hz'],legacy_received_rf_hz=float(old['received_frequency_hz']),
            waveform_minus_log_hz=r['received_rf_hypothesis_hz']-float(old['received_frequency_hz']),
            comparison_only=True))
    return matches


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    observations=[];stats=[];designs={}
    for session,path in SESSIONS.items():
        source=[json.loads(s) for s in path.read_text().splitlines()]
        selected=[dict(r,session=session) for r in source if strict(r)]
        if len({r['observation_id'] for r in selected})!=len(selected):raise ValueError('duplicate selected integration')
        observations.extend(selected);designs[session]=nuisance_design(selected)
        for sid in sorted({r['internal_satellite_id'] for r in selected}):
            rr=[r for r in selected if r['internal_satellite_id']==sid]
            times=[r['relative_time_hypothesis_s'] for r in rr]
            stats.append(dict(session=session,internal_id=sid,count=len(rr),first_relative_s=min(times),last_relative_s=max(times),
                received_rf_min_hz=min(r['received_rf_hypothesis_hz'] for r in rr),received_rf_max_hz=max(r['received_rf_hypothesis_hz'] for r in rr),
                verified_norad_id=None,verified_UTC=False,navigation_admitted=False))
    table(out/'satellite_observations.csv',[dict(session=r['session'],internal_satellite_id=r['internal_satellite_id'],
        observation_id=r['observation_id'],integration_sample=r['integration_epoch_complex_sample'],
        relative_time_hypothesis_s=r['relative_time_hypothesis_s'],received_rf_hypothesis_hz=r['received_rf_hypothesis_hz'],
        nominal_channel_hz=F0,received_minus_nominal_hz=r['received_rf_hypothesis_hz']-F0,
        norad_id=None,utc=None,total_frequency_sigma_hz=None,navigation_admissible=False) for r in observations])
    table(out/'satellite_summary.csv',stats)
    with (args.audit/'legacy_ring_alerts.csv').open(newline='') as f:logs=list(csv.DictReader(f))
    matches=match_logs(observations,logs);table(out/'legacy_comparisons.csv',matches)
    save(out/'frequency_nuisance_design.json',designs)
    timing=[]
    for session,hour,minute in [('five_minute',18,59),('ten_minute',19,41)]:
        local=datetime(2026,10,30,hour,minute,tzinfo=ZoneInfo('America/Chicago'))
        timing.append(dict(session=session,recording_note_local=local.isoformat(),
            provisional_UTC=local.astimezone(timezone.utc).isoformat(),UTC_verified=False,
            interpretation='Minute-level note interpreted in America/Chicago, not first-sample hardware UTC.'))
    timing.append(dict(session='ten_minute',analyst_chosen_UTC='2026-10-31T00:41:06.203Z',UTC_verified=False,
        interpretation='Original note says I used this time to get results; acquisition provenance/latency/clock accuracy unspecified.'))
    save(out/'timing_evidence.json',timing)
    historical=load_tles(args.tle,source='Original user-supplied Space-Track GP_HISTORY export')
    save(out/'historical_TLE_requirements.json',dict(available_catalog_ids=sorted({r.norad_id for r in historical}),
        available_epochs=[r.epoch_utc.isot for r in historical],
        required_mapping_first=[dict(session=s,internal_ids=[r['internal_id'] for r in stats if r['session']==s],catalog_ids=None) for s in SESSIONS],
        October_request_dates=['2026-10-29','2026-10-31'],
        predicted_only_candidates=[dict(name='IRIDIUM 126',norad_id=42809),dict(name='IRIDIUM 132',norad_id=42961)],
        known_conditional_candidate=dict(internal_id=67,norad_id=43931,dated_mapping_verified=False),
        undated_short_capture_claim=dict(internal_id=43,name='IRIDIUM 140',norad_id=43252,mapping_source='PDF screenshot says 2020 map',capture_date=None),
        warning='No ID+100 conversion. Predicted names do not identify received IDs. NORADs for 71/65/72/99 cannot be specified honestly until a dated mapping is supplied.'))
    readiness=[]
    for r in observations:readiness.append(dict(observation_id=r['observation_id'],session=r['session'],reasons=admission_reasons(r),navigation_admissible=False))
    save(out/'admission_status.json',readiness)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(3,1,figsize=(11,10),layout='constrained')
    for ax,session in zip(axes,SESSIONS):
        for sid in sorted({r['internal_satellite_id'] for r in observations if r['session']==session}):
            rr=[r for r in observations if r['session']==session and r['internal_satellite_id']==sid]
            ax.scatter([r['relative_time_hypothesis_s'] for r in rr],[r['received_rf_hypothesis_hz']-F0 for r in rr],s=18,label='protocol ID '+str(sid))
        ax.set(title=session+' — separate source clock; NORAD/UTC unverified',xlabel='Recording-relative seconds (nominal sample clock)',ylabel='Received minus channel-7 nominal (Hz)');ax.legend();ax.grid(alpha=.2)
    fig.savefig(out/'recovered_frequency_tracks.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,4),layout='constrained')
    for session in ('five_minute','ten_minute'):
        rr=[r for r in matches if r['session']==session]
        axes[0].scatter([r['independent_relative_s'] for r in rr],[r['waveform_minus_log_hz'] for r in rr],s=16,label=session)
        axes[1].scatter([r['independent_relative_s'] for r in rr],[1000*r['waveform_minus_log_s'] for r in rr],s=16,label=session)
    axes[0].set(xlabel='Session-relative seconds',ylabel='Waveform minus archived log frequency (Hz)')
    axes[1].set(xlabel='Session-relative seconds',ylabel='Prefix integration minus log event time (ms)')
    for ax in axes:ax.legend();ax.grid(alpha=.2)
    fig.suptitle('Post-extraction comparisons only; neither difference calibrates UTC or RF uncertainty')
    fig.savefig(out/'legacy_comparison.png',dpi=150);plt.close(fig)
    preservation=json.loads((args.audit/'preservation_reference.json').read_text())
    for path,sha in preservation.items():
        with Path(path).open('rb') as f:
            if fingerprint(f)['sha256']!=sha:raise ValueError('preserved source changed:'+path)
    # Recheck raw sources and archives against the inventory, not filesystem dates.
    with (args.audit/'inventory.csv').open(newline='') as f:inventory=list(csv.DictReader(f))
    for r in inventory:
        if r['kind']=='file':
            with (ROOT/r['source']).open('rb') as stream:
                if fingerprint(stream)['sha256']!=r['sha256']:raise ValueError('raw/source file changed')
    summary=dict(assessment='INCONCLUSIVE',protocol_identity_recovery='PASS',
        independently_identified_NORAD_count=0,multi_satellite_positioning='NOT_RUN_MISSING_IDENTITY_TIMING_ORBIT_CALIBRATION_EVIDENCE',
        position_estimate=None,position_error_m=None,position_covariance=None,
        position_Jacobian_rank=None,position_singular_values=None,blind_multistart_run=False,chronological_position_holdout_run=False,
        sessions_linked=False,strict_packet_count=len(observations),counts=stats,
        navigation_admitted_count=0,preserved_navigation_and_firmware_files=len(preservation),all_checked_source_hashes_preserved=True,
        source_observation_sha256={s:hashlib.sha256(p.read_bytes()).hexdigest() for s,p in SESSIONS.items()},
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        minimum_next_step='Dated independent protocol-to-NORAD mapping for 71/65/72/99 (and verify 67), capture UTC/sample-clock evidence, historical elements for those identified objects on Oct29-31, calibrated frequency/shared-clock covariance and satellite-specific transmitter priors. Do not merge receiver locations or clocks across sessions.')
    save(out/'summary.json',summary)
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--audit',type=Path,default=ROOT/'docs/stage96/archive_audit')
    p.add_argument('--tle',type=Path,default=Path('C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt'));run(p.parse_args())
