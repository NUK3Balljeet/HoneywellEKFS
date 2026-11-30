"""Compile/run native synthetic-board sketch benchmark. Never accesses hardware."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.acquisition_hwa2 import parse,Recorder2


def compile_simulator(output,period_us=None):
    out=Path(output);out.mkdir(parents=True,exist_ok=True)
    vcvars=Path('C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Auxiliary/Build/vcvars64.bat')
    compiler=Path('C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Tools/MSVC/14.51.36231/bin/Hostx64/x64/cl.exe')
    env=os.environ.copy()
    text=subprocess.check_output('call "'+str(vcvars)+'" >nul && set',shell=True,text=True,errors='replace')
    for line in text.splitlines():
        if '=' in line and not line.startswith('='):
            k,v=line.split('=',1);env[k]=v
    exe=out/'timing86_sim.exe'
    cmd=[str(compiler),'/nologo','/EHsc','/std:c++14','/O2',str(ROOT/'tests/fixtures/stage86/simulator.cpp'),'/I'+str(ROOT/'tests/fixtures/stage86'),'/Fe:'+str(exe),'/Fo:'+str(out/'timing86_sim.obj')]
    if period_us is not None:cmd.append('/DHWA_POLL_US='+str(period_us)+'UL')
    result=subprocess.run(cmd,env=env,capture_output=True,text=True)
    (out/'native_compile.txt').write_text(result.stdout+'\n'+result.stderr)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)
    return exe


def benchmark(output):
    out=Path(output);out.mkdir(parents=True,exist_ok=False);exe=compile_simulator(out/'build');results={}
    for scenario in ['healthy','faults','noready']:
        wire=out/(scenario+'.bin');result=subprocess.check_output([str(exe),str(wire),scenario],text=True);metrics=json.loads(result)
        raw=wire.read_bytes();frames=raw.splitlines(keepends=True);packets=[parse(x) for x in frames];data=[p for p in packets if p.kind=='D']
        lengths=[len(x) for x,p in zip(frames,packets) if p.kind=='D'];starts=[int(p.fields['bno_start_us']) for p in data]
        metrics.update(data_frames=len(data),wire_bytes=len(raw),minimum_data_frame_bytes=min(lengths),maximum_data_frame_bytes=max(lengths),mean_data_frame_bytes=sum(lengths)/len(lengths),observation_intervals_us=[b-a for a,b in zip(starts,starts[1:])])
        begin=time.perf_counter_ns()
        for repeat in range(10):
            for frame in frames:parse(frame)
        metrics['host_parse_ns_per_frame']=(time.perf_counter_ns()-begin)/(10*len(frames))
        with Recorder2(out/(scenario+'_capture'),asset='SYNTHETIC_BOARD_NOT_HARDWARE') as recorder:
            for i in range(0,len(raw),137):recorder.consume(raw[i:i+137],host_utc='2000-01-01T00:00:00+00:00',host_monotonic_ns=i)
        results[scenario]=metrics
    sweep=[]
    for period in [40000,20000,10000]:
        variant=compile_simulator(out/('build_'+str(period)),period)
        wire=out/('period_'+str(period)+'.bin');result=json.loads(subprocess.check_output([str(variant),str(wire),'healthy'],text=True))
        frames=wire.read_bytes().splitlines(keepends=True);data=[parse(f) for f in frames if parse(f).kind=='D']
        result.update(requested_period_us=period,data_frames=len(data),simulated_delivered_Hz=len(data)/30,physical_measurement=False)
        sweep.append(result)
    before=out/'before_after_simulation.json'
    before.write_text(json.dumps({'legacy_25_sample_cycle_assumption':'24 intervals 40000us plus one 232000us, based on V5 observation; model only','legacy_cycle_rate_hz':25/((24*40000+232000)*1e-6),'new_default_period_us':50000,'new_maximum_frame_bytes':512,'worst_case_20Hz_UART_utilization':512*20*10/115200,'physical_latency_measured':False,'actual_hardware_rate_verified':False,'results':results,'synthetic_rate_sweep':sweep},indent=2)+'\n')
    print(json.dumps({k:{x:y for x,y in v.items() if x!='observation_intervals_us'} for k,v in results.items()},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);args=p.parse_args();benchmark(args.output)
