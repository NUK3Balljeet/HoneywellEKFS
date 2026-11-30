"""Read-only IRA coordinate provenance and conditional historical-orbit checks.

Reconstructs header fields from preserved waveform demodulation bits using the
pinned decoder. No receiver position enters this program. Does not assign new
NORADs, certify timing, fit navigation or create production EKF measurements.
"""
import argparse
import ast
from collections import Counter
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT/'src',ROOT/'.audit_dependencies',ROOT/'tools',ROOT/'tools/vendor/iridium_toolkit_7938ae032e2a'):sys.path.insert(0,str(p))
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar
import bitsparser
from honeywell_nav.frames import WGS84_A,WGS84_F,ned_to_ecef
from honeywell_nav.orbits.tle import load_tles,select_tle
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames,UtcEpoch
from honeywell_nav.orbits.propagation import OrbitPropagator
from audit_multisatellite_archive import save,table

SOURCES={'five_minute':ROOT/'docs/independent_iridium/run_v2/observations.jsonl',
         'ten_minute':ROOT/'docs/stage96/ten_minute_recovery/observations.jsonl'}
SCREENSHOTS=[Path('C:/Users/vardh/AppData/Local/Temp/codex-clipboard-ad70b953-f918-49a9-8541-42f457a667a9.png'),
             Path('C:/Users/vardh/AppData/Local/Temp/codex-clipboard-d61e7398-4068-4311-9321-4d62b397c465.png')]


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def signed12(bits):
    if len(bits)!=12 or set(bits)-{'0','1'}:raise ValueError('12 binary coordinate bits required')
    return int(bits[1:],2)-int(bits[0])*2048


def header_fields(bits):
    if len(bits)<63:raise ValueError('complete BCH-decoded 63-bit header required')
    return int(bits[:7],2),int(bits[7:13],2),[signed12(bits[k:k+12]) for k in (13,25,37)]


def geodetic_km(xyz_km):
    """WGS84 display conversion only, distinct from toolkit geocentric display."""
    x,y,z=np.asarray(xyz_km)*1000;rho=np.hypot(x,y);e2=WGS84_F*(2-WGS84_F)
    if np.linalg.norm([x,y,z])<1e6:raise ValueError('nonterrestrial coordinate radius')
    lat=np.arctan2(z,rho*(1-e2));lon=np.arctan2(y,x)
    for _ in range(15):
        n=WGS84_A/np.sqrt(1-e2*np.sin(lat)**2);lat=np.arctan2(z+e2*n*np.sin(lat),rho)
    n=WGS84_A/np.sqrt(1-e2*np.sin(lat)**2)
    h=rho*np.cos(lat)+z*np.sin(lat)-n*(1-e2*np.sin(lat)**2)
    return float(np.degrees(lat)),float(np.degrees(lon)),float(h/1000)


def coordinate_kind(height_km):
    # Diagnostic policy; original screenshot generator's exact thresholds absent.
    if abs(height_km)<20:return 'spot_beam_ground_candidate'
    if height_km>100:return 'spacecraft_candidate'
    return 'unknown_coordinate_role'


def packet_from_row(row):
    d=row['demodulation'];bits=d['bitstream'];freq=row['received_rf_hypothesis_hz']
    bitsparser.set_opts(SimpleNamespace(errorfile=None,channelize=False,uwec=False,harder=False,
        perfect=False,freqclass=True,forcetype=None,linefilter={'type':'All'},ofmt=[],verbose=False))
    line=f"RAW: u-coordinate-audit {row['relative_time_hypothesis_s']*1000:.6f} {round(freq)} A:OK I:000000001 {d['decision_phase_confidence_percent']}% {max(d['symbol_mean_amplitude_counts'],1e-10):.8f} {len(bits)} {bits}"
    with patch('fileinput.lineno',return_value=1):packet=bitsparser.Message(line).upgrade()
    words=bitsparser.de_interleave3(bitsparser.symbol_reverse(bits)[24:120])
    checks=[dict(syndrome_zero=bitsparser.ndivide(1207,w[:31])==0,even_parity=w.count('1')%2==0) for w in words]
    return packet,checks


def recover_coordinates():
    records=[]
    for session,path in SOURCES.items():
        for text in path.read_text().splitlines():
            row=json.loads(text);decoded=row.get('decoded',{})
            if decoded.get('packet_class')!='IridiumRAMessage' or not row.get('demodulation',{}).get('bitstream'):continue
            packet,checks=packet_from_row(row)
            if not hasattr(packet,'bitstream_bch') or len(packet.bitstream_bch)<63:continue
            sid,beam,units=header_fields(packet.bitstream_bch)
            xyz=np.array(units,dtype=float)*4
            try:lat,lon,h=geodetic_km(xyz)
            except ValueError:lat=lon=h=None
            radius=float(np.linalg.norm(xyz));geocentric=float(np.degrees(np.arctan2(xyz[2],np.hypot(*xyz[:2]))))
            trailer=str(getattr(packet,'trailer',''));errors=list(getattr(packet,'error_msg',[]))
            warnings=errors.copy()
            if getattr(packet,'ecc_cut',False):warnings.append('BCH_payload_cut')
            if trailer not in ('','{OK}'):warnings.append('packet_trailer:'+trailer)
            header_valid=len(checks)==3 and all(c['syndrome_zero'] and c['even_parity'] for c in checks)
            records.append(dict(session=session,observation_id=row['observation_id'],relative_s=row['relative_time_hypothesis_s'],
                internal_id=sid,spot_beam_id=beam,x_units_4km=units[0],y_units_4km=units[1],z_units_4km=units[2],
                ecef_x_km=float(xyz[0]),ecef_y_km=float(xyz[1]),ecef_z_km=float(xyz[2]),
                geocentric_latitude_deg=geocentric,geodetic_latitude_deg=lat,longitude_deg=lon,
                WGS84_model_height_km=h,radius_km=radius,toolkit_approx_altitude_km=radius-6378+23,
                diagnostic_position_type='invalid_radius' if h is None else coordinate_kind(h),
                raw_header_BCH_and_parity_valid=header_valid,header_checks=checks,
                original_pipeline_identity_valid=decoded.get('protocol_identity_validated',False),
                packet_error=bool(packet.error),packet_errors=errors,payload_trailer=trailer,
                payload_BCH_cut=bool(getattr(packet,'ecc_cut',False)),warnings=warnings,
                frequency_consistency=row['valid_carrier_estimate'],
                original_payload_text=decoded.get('packet_payload_text',''),
                header63_sha256=hashlib.sha256(packet.bitstream_bch[:63].encode()).hexdigest(),
                source_demod_bits_sha256=hashlib.sha256(row['demodulation']['bitstream'].encode()).hexdigest(),
                norad_id=None,absolute_UTC=None,navigation_admissible=False))
    return records


class OrbitSeries:
    def __init__(self,tle,session):
        self.origin=datetime(2026,10,30,23,59,tzinfo=timezone.utc) if session=='five_minute' else datetime(2026,10,31,0,41,tzinfo=timezone.utc)
        self.frames=ArchivedTimeFrames(ROOT/'tests/data/orbits/finals2000A.all',ROOT/'tests/data/orbits/Leap_Second.dat',
            allow_predictive_eop=True,provenance='Receiver-free IRA-coordinate comparison; predictive EOP diagnostic only')
        self.service=OrbitPropagator(self.frames,maximum_tle_age_days=3)
        records=load_tles(tle,source='Original user-supplied historical Space-Track 43931 export')
        self.record=select_tle(records,43931,self.epoch(-60),self.frames)
        grid=np.arange(-61,362 if session=='five_minute' else 662,.5)
        states=[self.service.propagate(self.record,self.epoch(t)) for t in grid]
        self.spline=CubicSpline(grid,[s.position_e_m for s in states],extrapolate=False)

    def epoch(self,t):return UtcEpoch((self.origin+timedelta(seconds=float(t))).isoformat(timespec='microseconds').replace('+00:00','Z'))
    def exact(self,t):return np.array([self.service.propagate(self.record,self.epoch(v)).position_e_m for v in t])


def receiver_free_43931_check(records,tle,out):
    summaries=[];points=[];profiles=[]
    for session in SOURCES:
        series=OrbitSeries(tle,session)
        sv=[r for r in records if r['session']==session and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spacecraft_candidate']
        ids=sorted({r['internal_id'] for r in sv});lags=[0,6.203] if session=='ten_minute' else [0]
        if session=='five_minute':
            rr=sorted([r for r in sv if r['internal_id']==67],key=lambda r:r['relative_s'])
            t=np.array([r['relative_s'] for r in rr]);decoded=np.array([[r['ecef_'+a+'_km']*1000 for a in 'xyz'] for r in rr])
            train=np.arange(len(rr))<2*len(rr)//3
            def score(lag):return float(np.mean(np.sum((series.spline(t[train]+lag)-decoded[train])**2,axis=1)))
            grid=np.arange(-60,60.001,1);k=int(np.argmin([score(g) for g in grid]));opt=minimize_scalar(score,bounds=(max(-60,grid[k]-1),min(60,grid[k]+1)),method='bounded')
            lag=float(opt.x);lags.append(lag);p=series.exact(t+lag);distance=np.linalg.norm(p-decoded,axis=1)/1000
            summaries.append(dict(session=session,internal_id=67,tested_norad_id=43931,
                experiment='receiver-free decoded spacecraft-position training fit',time_adjustment_s=lag,
                spacecraft_points=len(rr),training_points=int(sum(train)),heldout_points=int(sum(~train)),
                training_position_RMS_km=float(np.sqrt(np.mean(distance[train]**2))),heldout_position_RMS_km=float(np.sqrt(np.mean(distance[~train]**2))),
                orbit_interpolation_max_m=float(np.max(np.linalg.norm(p-series.spline(t+lag),axis=1))),
                independent_receiver_location_used=False,independent_UTC_verified=False,NORAD_mapping_independently_verified=False,
                interpretation='Independent on-air coordinate agreement supports candidate orbit; time is fitted, coordinate age/orbit errors unknown; no catalog search proof.'))
            profiles.extend(dict(lag_s=float(g),training_spacecraft_position_RMS_km=float(np.sqrt(score(g))/1000)) for g in grid)
        for sid in ids:
            rr=[r for r in sv if r['internal_id']==sid]
            t=np.array([r['relative_s'] for r in rr]);decoded=np.array([[r['ecef_'+a+'_km']*1000 for a in 'xyz'] for r in rr])
            for lag in lags:
                p=series.exact(t+lag);dist=np.linalg.norm(p-decoded,axis=1)/1000
                summaries.append(dict(session=session,internal_id=sid,tested_norad_id=43931,
                    experiment='compare available orbit at declared shared session shift',time_adjustment_s=float(lag),
                    spacecraft_points=len(rr),position_RMS_km=float(np.sqrt(np.mean(dist**2))),maximum_position_difference_km=float(max(dist)),
                    independent_UTC_verified=False,NORAD_mapping_independently_verified=False))
                for r,pp,d in zip(rr,p,dist):points.append(dict(session=session,internal_id=sid,observation_id=r['observation_id'],relative_s=r['relative_s'],shift_s=float(lag),
                    tested_norad_id=43931,predicted_UTC=series.epoch(r['relative_s']+lag).isot,
                    predicted_x_km=float(pp[0]/1000),predicted_y_km=float(pp[1]/1000),predicted_z_km=float(pp[2]/1000),
                    decoded_x_km=r['ecef_x_km'],decoded_y_km=r['ecef_y_km'],decoded_z_km=r['ecef_z_km'],distance_km=float(d)))
    save(out/'orbit_comparison.json',summaries);table(out/'orbit_comparison_points.csv',points);table(out/'coordinate_timing_profile.csv',profiles)
    return summaries,points,profiles


def beam_pairs(records):
    pairs=[]
    for g in records:
        if not g['raw_header_BCH_and_parity_valid'] or g['diagnostic_position_type']!='spot_beam_ground_candidate':continue
        candidates=[s for s in records if s['session']==g['session'] and s['internal_id']==g['internal_id'] and s['spot_beam_id']==g['spot_beam_id']
            and s['raw_header_BCH_and_parity_valid'] and s['diagnostic_position_type']=='spacecraft_candidate' and abs(s['relative_s']-g['relative_s'])<=20]
        if not candidates:continue
        s=min(candidates,key=lambda r:abs(r['relative_s']-g['relative_s']))
        gp=np.array([g['ecef_'+a+'_km'] for a in 'xyz']);sp=np.array([s['ecef_'+a+'_km'] for a in 'xyz']);line=sp-gp
        up=-ned_to_ecef(*np.deg2rad([g['geodetic_latitude_deg'],g['longitude_deg']]))[:,2]
        pairs.append(dict(session=g['session'],internal_id=g['internal_id'],spot_beam_id=g['spot_beam_id'],
            ground_observation_id=g['observation_id'],spacecraft_observation_id=s['observation_id'],
            spacecraft_minus_ground_epoch_s=s['relative_s']-g['relative_s'],
            ground_to_spacecraft_range_km=float(np.linalg.norm(line)),
            spacecraft_elevation_at_ground_point_deg=float(np.degrees(np.arcsin(np.clip(line@up/np.linalg.norm(line),-1,1)))),
            geocentric_subpoint_ground_angle_deg=float(np.degrees(np.arccos(np.clip(sp@gp/(np.linalg.norm(sp)*np.linalg.norm(gp)),-1,1)))),
            ground_packet_warnings=g['warnings'],spacecraft_packet_warnings=s['warnings'],
            interpretation='Nearest on-air spacecraft epoch within 20s, same ID/beam; not a calibrated antenna footprint, no NORAD/timing proof.'))
    return pairs


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    inputs=[*SOURCES.values(),Path(args.tle),ROOT/'tools/vendor/iridium_toolkit_7938ae032e2a/bitsparser.py',
            ROOT/'HoneywellPrviousYearGithubRepo/projProp/srcProp/SatIDmap.py',*args.screenshots]
    hashes={str(p):sha(p) for p in inputs}
    (out/'screenshots').mkdir()
    for p in args.screenshots:shutil.copyfile(p,out/'screenshots'/p.name)
    records=recover_coordinates()
    with (out/'coordinate_records.jsonl').open('x',encoding='utf-8') as f:
        for r in records:f.write(json.dumps(r,allow_nan=False)+'\n')
    table(out/'coordinate_records.csv',records)
    # Representative manually read integer triples; not an OCR reconstruction of
    # the full CSV. Original screenshot review flags remain in the preserved PNGs.
    examples=[('five_minute',71,15.896,[-82,-837,1577]),('five_minute',67,76.552,[-271,-1476,972]),
              ('ten_minute',72,4.156,[-406,-1173,1286]),('ten_minute',99,132.047,[275,-1420,1051]),
              ('ten_minute',65,486.377,[-488,-1234,1198])]
    checks=[]
    for session,sid,time,units in examples:
        rr=[r for r in records if r['session']==session and r['internal_id']==sid and [r['x_units_4km'],r['y_units_4km'],r['z_units_4km']]==units]
        match=min(rr,key=lambda r:abs(r['relative_s']-time)) if rr else None
        checks.append(dict(session=session,internal_id=sid,screenshot_relative_time_s_approx=time,
            manually_read_units4km=units,integer_coordinate_match=match is not None,
            independently_redecoded_observation_id=None if match is None else match['observation_id']))
    save(out/'screenshot_field_checks.json',dict(method='Representative manual integer transcription; no full CSV/OCR reconstruction claimed.',examples=checks,
        visible_review_flags_retained=['HEADER_BCH_PARITY_OK','PARTIAL_BCH','INCOMPLETE_PAGES','PARITY_FAILURE','REVIEW_HEADER_PARITY_OR_END'],
        exact_original_CSV_generator_recovered=False))
    mapping_path=ROOT/'HoneywellPrviousYearGithubRepo/projProp/srcProp/SatIDmap.py'
    tree=ast.parse(mapping_path.read_text());mapping=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CORRELATIONS' for t in n.targets))
    save(out/'archived_named_spacecraft_map.json',dict(source=str(mapping_path),sha256=sha(mapping_path),key_domain='Named IRIDIUM spacecraft numbers, NOT received 7-bit protocol IDs',mapping=mapping,
        observed_protocol_ids_present_as_keys=[k for k in [65,67,71,72,99] if k in mapping],validity_interval_for_protocol_mapping=None))
    pair=beam_pairs(records);table(out/'beam_geometry.csv',pair)
    summaries,points,profiles=receiver_free_43931_check(records,args.tle,out)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(11,8),layout='constrained')
    for session in SOURCES:
        rr=[r for r in records if r['session']==session and r['raw_header_BCH_and_parity_valid']]
        axes[0].scatter([r['relative_s'] for r in rr],[r['WGS84_model_height_km'] for r in rr],s=15,label=session)
    axes[0].set(xlabel='Separate session-relative seconds',ylabel='Derived WGS84 model height (km)',title='Decoded ground versus spacecraft coordinate populations');axes[0].legend()
    for sid in [67,71]:
        rr=[r for r in points if r['session']=='five_minute' and r['internal_id']==sid and abs(r['shift_s'])>1]
        axes[1].semilogy([r['relative_s'] for r in rr],[r['distance_km'] for r in rr],'o',label='ID '+str(sid)+' vs available NORAD43931')
    axes[1].set(xlabel='Five-minute relative seconds',ylabel='Decoded SV versus SGP4 distance (km)',title='Common shift fitted from ID67 coordinates; no receiver location used');axes[1].legend()
    fig.savefig(out/'coordinate_orbit_comparison.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for ax,session in zip(axes,SOURCES):
        for sid in sorted({r['internal_id'] for r in records if r['session']==session}):
            rr=[r for r in records if r['session']==session and r['internal_id']==sid and r['raw_header_BCH_and_parity_valid']]
            for kind,marker in [('spacecraft_candidate','o'),('spot_beam_ground_candidate','x')]:
                selected=[r for r in rr if r['diagnostic_position_type']==kind]
                ax.scatter([r['longitude_deg'] for r in selected],[r['geodetic_latitude_deg'] for r in selected],marker=marker,s=20,label=str(sid)+' '+('SV' if marker=='o' else 'ground'))
        ax.set(title=session+' — direct header coordinates',xlabel='Derived longitude (deg)',ylabel='Derived geodetic latitude (deg)');ax.legend(fontsize=7);ax.grid(alpha=.2)
    fig.suptitle('No receiver position, NORAD assignment or fitted time used to generate these coordinates')
    fig.savefig(out/'decoded_spacecraft_and_beam_tracks.png',dpi=150);plt.close(fig)
    if any(sha(p)!=h for p,h in hashes.items()):raise RuntimeError('original input changed')
    counts={}
    for session in SOURCES:
        counts[session]={str(sid):dict(total=sum(r['session']==session and r['internal_id']==sid for r in records),
            header_valid_spacecraft=sum(r['session']==session and r['internal_id']==sid and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spacecraft_candidate' for r in records),
            header_valid_ground=sum(r['session']==session and r['internal_id']==sid and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spot_beam_ground_candidate' for r in records)) for sid in [65,67,71,72,99]}
    save(out/'summary.json',dict(assessment='INCONCLUSIVE_FOR_INDEPENDENT_NORAD_IDENTIFICATION',coordinate_packet_origin_verified=True,
        screenshot_exact_CSV_generator_recovered=False,counts=counts,coordinate_records=len(records),beam_pairs=len(pair),
        orbit_comparison=summaries,NORAD_mapping_independently_verified=[],production_admitted=0,
        multisatellite_blind_positioning_run=False,reason='Only historical43931 orbit supplied; no dated independent protocol mapping for other IDs. Orbit/beam agreement remains supporting evidence.',
        input_sha256=hashes,script_sha256=sha(Path(__file__)),all_input_hashes_preserved=True))
    print(json.dumps(dict(counts=counts,orbit_comparison=summaries),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--screenshots',type=Path,nargs=2,default=SCREENSHOTS,help='Original PNGs or byte-identical archived copies')
    p.add_argument('--tle',type=Path,default=Path('C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt'));run(p.parse_args())
