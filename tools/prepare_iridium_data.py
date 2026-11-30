"""Reproduce Stage 5.5 preparation without modifying sources or running an EKF.

Run from any directory with --output pointing to a NEW directory. Full original
files are hashed in 1 MiB chunks; IQ analysis uses five windows of at most 8 MiB.
Archive IQ is read only at its prefix, avoiding deep deflate seeks. See report.
"""

import argparse
import base64
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from honeywell_nav.recorded_iridium import read_zip_log
from honeywell_nav.recorded_iridium.provenance import file_fingerprint, sha256_stream, write_snapshot
from honeywell_nav.recorded_iridium.iq import (read_window, read_zip_prefix, u8_hypothesis,
                                              compare_logged_burst, MAX_WINDOW_BYTES)

PREFIX = "Honeywell 2026 Fall /"
ARCHIVES = {"A": "Honeywell 2026 Fall -20261115T004107Z-1-001.zip",
            "B": "Honeywell 2026 Fall -20261115T004107Z-1-003.zip"}
IQ = "capture_ira_10min-002.iq"
FS_HYPOTHESIS = 2400000.0


def save_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def manifest():
    files = {key: file_fingerprint(ROOT/name) for key,name in ARCHIVES.items()}
    files["ten_minute_iq"] = file_fingerprint(ROOT/IQ)
    members = []
    for key, name in ARCHIVES.items():
        with ZipFile(ROOT/name) as archive:
            for info in archive.infolist():
                relative = info.filename.removeprefix(PREFIX)
                item = {"archive_id": key, "member_path": info.filename,
                        "size_bytes": info.file_size, "compressed_bytes": info.compress_size,
                        "crc32_central_directory": f"{info.CRC:08x}",
                        "directory": info.is_dir(), "sha256": None,
                        "hash_scope": "container_hash_and_member_CRC_only"}
                # All project notes, plots, logs, source; reference libraries and
                # large IQ/MAT payloads retain container hash+CRC, never masquerade
                # as fully member-hashed files.
                if not info.is_dir() and not relative.startswith(("Resources/", "Trade Study 2/")) and Path(relative).suffix.lower() not in (".iq", ".mat"):
                    with archive.open(info, "r") as stream:
                        item["sha256"], size = sha256_stream(stream)
                    if size != info.file_size:
                        raise RuntimeError("archive member length changed")
                    item["hash_scope"] = "complete_uncompressed_member"
                members.append(item)
    notes = {"archive_id": "A", "member_path": PREFIX+"Tyson/Data/5 and 10 minute recording info.docx"}
    recordings = []
    for minutes, archive, coords, start in [(5,"A",[44.987777,-93.234399],"2026-10-30 18:59"),
                                          (10,"B",[44.987374,-93.231784],"2026-10-30 19:41")]:
        recordings.append({"label": f"{minutes}min", "parsed_log": {"archive_id": archive,
                           "member_path": PREFIX+f"gr_iridium/{minutes}min.parsed"},
            "iq_location": {"file_id":"ten_minute_iq"} if minutes == 10 else
                {"archive_id":"B", "member_path":PREFIX+"Tyson/Data/capture_ira_5min.iq"},
            "association_status": "plausible_by_name_and_size_NOT_acquisition_authenticated",
            "acquisition_note": notes, "reported_settings": {"status":"written_notes_not_hardware_verified",
                "start_text":start, "timezone":None, "tuner_center_hz":1625800000,
                "sample_rate_setting":2400000, "gain_db":40, "duration_s":minutes*60,
                "latitude_longitude_degrees":coords},
            "analyst_timing_hypothesis": "2026-10-31T00:41:06.203 (unverified)" if minutes==10 else None,
            "unknowns": {key:None for key in ("sample_encoding","I_Q_order","channel_count",
                "sdr_model","sdr_serial","clock_reference","actual_sample_rate_hz","hardware_UTC_epoch",
                "RF_orientation","nominal_carrier_by_burst","NORAD_associations","frequency_covariance_hz2",
                "transmitter_frequency_prior","sample_loss_history","antenna_height_datum")}})
    return {"schema":"honeywell.iridium.provenance.v1", "prepared_utc":datetime.now(timezone.utc).isoformat(),
            "project_root_at_verification":str(ROOT),
            "immutability_policy":"exclusive_create_content_address; revisions create new snapshots; verify digest on read",
            "acquisition_authenticity":"not_established_by_this_preparation_hash",
            "files":files, "archive_members":members, "recordings":recordings,
            "historical_figures":"preserved analyst products; NOT recomputed observations or calibrated uncertainty",
            "legacy_mat_data":"2025-created workspaces; no assumed association to 2026 recordings"}


def summarize(records):
    rows = [r for r in records if r.relative_time_s is not None and r.estimated_burst_frequency_hz is not None]
    times = np.array([r.relative_time_s for r in rows])
    freqs = np.array([r.estimated_burst_frequency_hz for r in rows])
    unique = sorted(set(int(x) for x in freqs if float(x).is_integer()))
    sorted_times = np.sort(times)
    gaps = np.diff(sorted_times)
    largest = np.argsort(gaps)[-5:][::-1]
    return {"physical_lines":len(records),"numeric_time_frequency_rows":len(rows),
        "complete_valid_headers":sum(r.header_valid for r in records),
        "diagnostic_or_unparsed_lines":len(records)-len(rows),
        "message_counts":dict(Counter(r.message_type for r in rows)),
        "internal_id_counts":dict(Counter(str(r.internal_satellite_id) for r in rows if r.internal_satellite_id is not None)),
        "candidate_internal_id_counts_without_rejection_flags":dict(Counter(str(r.internal_satellite_id) for r in rows
            if r.internal_satellite_id is not None and not r.rejection_reasons)),
        "rejection_reason_counts":dict(Counter(x for r in records for x in r.rejection_reasons)),
        "any_rejection_lines":sum(bool(r.rejection_reasons) for r in records),
        "no_rejection_lines_NOT_EKF_ready":sum(not r.rejection_reasons for r in records),
        "time_span_s":[float(times.min()),float(times.max())],
        "frequency_span_hz":[float(freqs.min()),float(freqs.max())],
        "observed_integer_frequency_difference_gcd_hz":math.gcd(*(b-a for a,b in zip(unique,unique[1:]))),
        "frequency_mod_128_counts":dict(Counter(str(int(x)%128) for x in freqs)),
        "time_regressions":int(np.sum(np.diff(times)<0)),
        "repeated_time_frequency_pairs":len(rows)-len(set(zip(times,freqs))),
        "largest_logged_gaps_s":[{"from_s":float(sorted_times[i]),"to_s":float(sorted_times[i+1]),"gap_s":float(gaps[i])} for i in largest],
        "gap_meaning":"gaps in logged burst candidates, not proof of missing ADC samples",
        "median_inter_record_gap_s":float(np.median(gaps)),
        "ekf_observations_created":0}


def quality_plots(logs, out):
    plt.rcParams.update({"font.size":10,"axes.grid":True,"grid.alpha":0.2})
    for name, records in logs.items():
        rows=[r for r in records if r.relative_time_s is not None and r.estimated_burst_frequency_hz is not None]
        t=np.array([r.relative_time_s for r in rows]); f=np.array([r.estimated_burst_frequency_hz for r in rows])
        fig,ax=plt.subplots(figsize=(11,4.8),layout="constrained")
        for tag in sorted({r.message_type for r in rows}):
            mask=np.array([r.message_type==tag for r in rows]);ax.scatter(t[mask],f[mask]/1e6,s=14,label=tag,alpha=.75)
        ax.set(xlabel="Logged relative reception time [s]",ylabel="Estimated received burst frequency [MHz]",
               title=f"{name}: actual parsed records — received frequency, not Doppler")
        ax.legend(ncol=6,fontsize=9);fig.savefig(out/f"{name}_frequency.png",dpi=160);plt.close(fig)

        fig,axs=plt.subplots(2,2,figsize=(12,8),layout="constrained")
        counts=Counter(r.message_type for r in rows);axs[0,0].bar(counts.keys(),counts.values());axs[0,0].set(title="Numeric-prefix rows by message type",ylabel="Logged rows")
        ids=Counter(str(r.internal_satellite_id) for r in rows if r.internal_satellite_id is not None)
        axs[0,1].bar(ids.keys(),ids.values());axs[0,1].set(title="Decoded internal ID candidates\n(includes invalid ID 0; NOT NORAD)",xlabel="Internal Iridium ID",ylabel="Logged rows")
        conf=np.array([np.nan if r.confidence_percent is None else r.confidence_percent for r in rows])
        sc=axs[1,0].scatter(t,conf,c=[np.nan if r.snr_db is None else r.snr_db for r in rows],s=13,cmap="viridis")
        axs[1,0].set(xlabel="Relative time [s]",ylabel="Demodulation confidence [%]",title="Confidence is not frequency uncertainty");fig.colorbar(sc,ax=axs[1,0],label="Logged SNR [dB]")
        reasons=Counter(x for r in records for x in r.rejection_reasons)
        axs[1,1].barh(list(reasons),list(reasons.values()));axs[1,1].tick_params(axis='y',labelsize=8)
        axs[1,1].set(title="Interpretation/decoder rejection flags (overlap)",xlabel="Physical lines with flag")
        fig.suptitle(f"{name}: logged quality — all rows preserved; no EKF corrections")
        fig.savefig(out/f"{name}_quality.png",dpi=160);plt.close(fig)

        fig,axs=plt.subplots(2,2,figsize=(12,7),layout="constrained")
        unique=np.unique(f);diff=np.diff(unique)
        axs[0,0].hist(diff,bins=np.geomspace(max(1,diff.min()*.8),diff.max()*1.2,35));axs[0,0].set_xscale('log')
        axs[0,0].set(xlabel="Difference of adjacent unique frequencies [Hz, log scale]",ylabel="Count",title="Observed difference GCD = 128 Hz")
        axs[0,1].hist(np.mod(f,128),bins=np.arange(-.5,129.5,1));axs[0,1].set(xlabel="Received frequency modulo 128 Hz",ylabel="Rows",title="Output lattice; not calibrated estimator sigma")
        edges=np.arange(0,max(t)+10,10);axs[1,0].hist(t,bins=edges);axs[1,0].set(xlabel="Relative time [s]",ylabel="Rows / 10 s",title="Logged candidate coverage")
        st=np.sort(t);axs[1,1].plot(st[1:],np.diff(st),'.',markersize=3);axs[1,1].set(xlabel="Later relative time [s]",ylabel="Gap between logged rows [s]",title="Log gaps do not establish dropped ADC samples")
        fig.suptitle(f"{name}: quantization and gaps — actual logs only")
        fig.savefig(out/f"{name}_quantization_gaps.png",dpi=160);plt.close(fig)


def iq_checks(out, logs):
    plans=[("10min_start",None,IQ,0),("10min_middle",None,IQ,int(2*FS_HYPOTHESIS*299)),
           ("10min_end",None,IQ,int(2*FS_HYPOTHESIS*598)),
           ("5min_prefix","B",PREFIX+"Tyson/Data/capture_ira_5min.iq",0),
           ("short_prefix","A",PREFIX+"Tyson/Data/capture_ira.iq",0)]
    summaries=[]
    fig,axes=plt.subplots(len(plans),2,figsize=(13,13),layout="constrained")
    for row,(name,archive,source,offset) in enumerate(plans):
        raw=read_zip_prefix(ROOT/ARCHIVES[archive],source,count_bytes=MAX_WINDOW_BYTES) if archive else read_window(ROOT/source,offset_bytes=offset,count_bytes=MAX_WINDOW_BYTES)
        summary,plot=u8_hypothesis(raw,assumed_sample_rate_hz=FS_HYPOTHESIS,offset_bytes=offset)
        summary.update({"label":name,"source":source,"archive_id":archive})
        summaries.append(summary)
        times=plot['conditional_time_s'];power=plot['power_counts_squared']
        axes[row,0].plot(times,power,lw=.7)
        axes[row,0].set(title=f"{name}: 1 ms block power",xlabel="Conditional recording time [s]",ylabel="ADC counts²")
        if name.startswith('10min'): key='10min'
        elif name.startswith('5min'): key='5min'
        else:key=None
        if key:
            early=[r for r in logs[key] if r.relative_time_s is not None and times[0]<=r.relative_time_s<=times[-1]]
            for r in early:axes[row,0].axvline(r.relative_time_s,color='tab:red',alpha=.3,lw=.6)
            summary['logged_times_inside_conditional_window']=[r.relative_time_s for r in early]
            summary['conditional_logged_burst_probes']=[dict(compare_logged_burst(raw,
                relative_time_s=r.relative_time_s,
                estimated_burst_frequency_hz=r.estimated_burst_frequency_hz,
                assumed_tuner_center_hz=1625800000,assumed_sample_rate_hz=FS_HYPOTHESIS,
                offset_bytes=offset), source_line_number=r.line_number)
                for r in early if r.estimated_burst_frequency_hz is not None]
        freq=plot['frequency_hz']/1e3;spec=10*np.log10(np.maximum(plot['spectrum_counts_squared'],1e-20))
        axes[row,1].plot(freq,spec,lw=.7,label='byte0 + j byte1')
        axes[row,1].plot(-freq,spec,lw=.7,alpha=.65,label='swapped I/Q (mirror)')
        axes[row,1].set(title="Spectrum at peak power bin — unverified orientation",xlabel="Conditional baseband frequency [kHz]",ylabel="Relative spectral power [dB]")
        axes[row,1].legend(fontsize=7)
        del raw
    fig.suptitle("UNVERIFIED uint8 pairing, Fs=2.4 MS/s; red lines are parsed times\nNo sample-rate, channel-order or UTC certification",fontsize=13)
    fig.savefig(out/'iq_hypotheses.png',dpi=150);plt.close(fig)
    save_json(out/'iq_checks.json',{'windows':summaries,'analysis_bytes_read':len(plans)*MAX_WINDOW_BYTES,
        'full_file_hash_reads':'separate sequential 1 MiB reads; no full IQ array',
        'format_verified':False,'channel_order_verified':False,'actual_sample_rate_verified':False,
        'RF_orientation_verified':False,'new_Doppler_observations':0})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True,help='New directory (never overwritten)')
    args=parser.parse_args();out=args.output.resolve()
    # Do not even start reading originals if a derived output would be replaced.
    out.mkdir(parents=True,exist_ok=False)
    doc=manifest();path=write_snapshot(out,doc)
    logs={}
    for minutes,key in [(5,'A'),(10,'B')]:
        name=f'{minutes}min';records=list(read_zip_log(ROOT/ARCHIVES[key],PREFIX+f'gr_iridium/{name}.parsed'));logs[name]=records
        with (out/f'{name}_records.jsonl').open('x',encoding='utf-8',newline='\n') as stream:
            for record in records:
                data=asdict(record);data['raw_bytes_base64']=base64.b64encode(data.pop('raw_bytes')).decode('ascii')
                data['integration_blockers']=record.integration_blockers
                stream.write(json.dumps(data,sort_keys=True,allow_nan=False)+'\n')
    save_json(out/'quality_summary.json',{'manifest':path.name,'datasets':{k:summarize(v) for k,v in logs.items()}})
    quality_plots(logs,out);iq_checks(out,logs)
    # Re-fingerprint all top-level originals to verify full content preservation.
    final={key:file_fingerprint(ROOT/value['path']) for key,value in doc['files'].items()}
    if final != doc['files']:raise RuntimeError('original source fingerprint changed')
    save_json(out/'preservation_check.json',{'all_full_source_hashes_match':True,'sources':final,
        'manifest':path.name,'implementation_sources_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [Path(__file__),*sorted((ROOT/'src/honeywell_nav/recorded_iridium').glob('*.py'))]}})
    print(json.dumps({'output':str(out),'manifest':path.name,'source_hash_preservation':'PASS'},indent=2))


if __name__=='__main__':main()
