"""Compile-only new HWA2 profile. No ports, upload, EEPROM or library writes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cli',required=True);p.add_argument('--data-dir',required=True);p.add_argument('--output',required=True);args=p.parse_args()
    out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=False);sketch=ROOT/'firmware/HoneywellTiming86'
    sources={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in sketch.iterdir() if x.suffix in ('.ino','.h') and x.name!='BuildIdentity.h'}
    build=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest()[:16]
    (sketch/'BuildIdentity.h').write_text('#pragma once\n#define HWA_BUILD_ID "'+build+'"\n')
    config=out/'arduino-cli.yaml';config.write_text('directories:\n  data: '+json.dumps(str(Path(args.data_dir).resolve()))+'\n  downloads: '+json.dumps(str(out/'downloads'))+'\n  user: '+json.dumps(str(out/'user'))+'\nbuild_cache:\n  path: '+json.dumps(str(out/'cache'))+'\n')
    command=[args.cli,'--config-file',str(config),'compile','--fqbn','arduino:avr:uno','--build-path',str(out/'build'),'--libraries',str(ROOT/'libraries'),str(sketch)]
    r=subprocess.run(command,capture_output=True,text=True);(out/'compile.txt').write_text(r.stdout+'\n'+r.stderr)
    (out/'manifest.json').write_text(json.dumps(dict(build=build,sources=sources,command=command,returncode=r.returncode,flashed=False,EEPROM_used=False,independent_human_review='PENDING'),indent=2)+'\n')
    print(r.stdout,r.stderr);raise SystemExit(r.returncode)


if __name__=='__main__':main()
