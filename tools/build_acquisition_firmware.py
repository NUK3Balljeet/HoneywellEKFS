"""Compile only. Never uploads, discovers ports, or mutates installed libraries."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--cli',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--data-dir',required=True,help='Existing Arduino15 with installed cores; no installation performed')
    args=parser.parse_args();out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=False)
    sketch=ROOT/'firmware/HoneywellAcquisition';sources={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sketch.iterdir()) if p.suffix in ('.ino','.h') and p.name!='BuildIdentity.h'}
    build=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest()[:16]
    (sketch/'BuildIdentity.h').write_text('#pragma once\n#define HWA_BUILD_ID "'+build+'"\n')
    config=out/'arduino-cli.yaml'
    config.write_text('directories:\n  data: '+json.dumps(str(Path(args.data_dir).resolve()))+'\n  downloads: '+json.dumps(str(out/'downloads'))+'\n  user: '+json.dumps(str(out/'user'))+'\n')
    cmd=[args.cli,'--config-file',str(config),'compile','--fqbn','arduino:avr:uno','--build-path',str(out/'build'),'--libraries',str(ROOT/'libraries'),str(sketch)]
    completed=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True)
    (out/'compile.txt').write_text(completed.stdout+'\n'+completed.stderr)
    libraries={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'libraries').rglob('*') if p.suffix in ('.h','.cpp','.properties')}
    (out/'build_manifest.json').write_text(json.dumps(dict(build_id=build,sources=sources,libraries=libraries,
        command=cmd,returncode=completed.returncode,flashed=False,physical_board_verified=False),indent=2))
    print(completed.stdout,completed.stderr,flush=True)
    raise SystemExit(completed.returncode)

if __name__=='__main__':main()
