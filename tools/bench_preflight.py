"""Stage 8.2 software/OS inventory only. Never opens a port or runs avrdude.

No compile, upload, reset, I2C access, firmware upgrade, or admission operation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def inspect_hex(path):
    memory={};base=0;eof=False;records=0
    for line in Path(path).read_text().splitlines():
        if not line.strip():continue
        if eof or not line.startswith(':'):raise ValueError('invalid HEX framing or trailing records')
        try:raw=bytes.fromhex(line[1:])
        except ValueError as exc:raise ValueError('invalid HEX digits') from exc
        if len(raw)<5 or len(raw)!=raw[0]+5 or sum(raw)&255:raise ValueError('HEX length/checksum failure')
        size=raw[0];addr=int.from_bytes(raw[1:3],'big');kind=raw[3];data=raw[4:-1];records+=1
        if kind==0:
            for i,b in enumerate(data):
                target=base+addr+i
                if target in memory:raise ValueError('overlapping HEX bytes')
                memory[target]=b
        elif kind==1:
            if size or addr:raise ValueError('invalid HEX EOF')
            eof=True
        elif kind in (2,4):
            if size!=2 or addr:raise ValueError('invalid HEX address extension')
            base=int.from_bytes(data,'big')<<(4 if kind==2 else 16)
        elif kind in (3,5):
            if size!=4:raise ValueError('invalid HEX start address')
        else:raise ValueError('unknown HEX record type')
    if not eof or not memory:raise ValueError('incomplete/empty HEX')
    return dict(records=records,data_bytes=len(memory),lowest_address=min(memory),highest_address=max(memory),sha256=digest(path))

def inspect_release(root=ROOT):
    root=Path(root);repo=root/'firmware/HoneywellAcquisition';release=root/'docs/stage81_v1/compile_release'
    build=json.loads((release/'build_manifest.json').read_text())
    sources={name:digest(repo/name)==expected for name,expected in build['sources'].items()}
    libraries={name:digest(root/name)==expected for name,expected in build['libraries'].items()}
    identity=re.search(r'HWA_BUILD_ID\s+"([^"]+)"',(repo/'BuildIdentity.h').read_text()).group(1)
    commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    tag=subprocess.check_output(['git','-C',str(repo),'rev-parse','v8.1.0^{commit}'],text=True).strip()
    clean=not subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip()
    hexfile=release/'build/HoneywellAcquisition.ino.hex';hexinfo=inspect_hex(hexfile)
    return dict(build_id=build['build_id'],build_identity_matches=identity==build['build_id'],
        compile_succeeded=build['returncode']==0,source_hashes_match=all(sources.values()),
        library_hashes_match=all(libraries.values()),firmware_commit=commit,tag_commit=tag,tag_matches=commit==tag,
        firmware_tree_clean=clean,hex=hexinfo,within_UNO_application_flash=hexinfo['highest_address']<32256,
        current_physical_firmware_known=False)

def inventory():
    release=inspect_release()
    from serial.tools import list_ports # OS enumeration only; no Serial constructor
    ports=[dict(device=p.device,description=p.description,hwid=p.hwid,vid=p.vid,pid=p.pid,
                serial_number=p.serial_number) for p in list_ports.comports()]
    candidates=[p['device'] for p in ports if p['vid'] is not None and 'Bluetooth' not in p['description']]
    home=Path('C:/Users/vardh');data=home/'AppData/Local/Arduino15'
    paths=dict(arduino_cli=home/'AppData/Local/Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe',
        avrdude=data/'packages/arduino/tools/avrdude/8.0.0-arduino1/bin/avrdude.exe',
        avrdude_configuration=data/'packages/arduino/tools/avrdude/8.0.0-arduino1/etc/avrdude.conf',
        core=data/'packages/arduino/hardware/avr/1.8.8',
        deps_stage2=home/'AppData/Local/Temp/honeywell-stage2-python-deps',
        deps_stage55=home/'AppData/Local/Temp/honeywell-stage55-python-deps',
        deps_stage6=home/'AppData/Local/Temp/honeywell-stage6-python-deps')
    return dict(release=release,OS_serial_ports=ports,USB_serial_candidates=candidates,
        candidate_identity_verified=False,tools={key:dict(path=str(path),exists=path.exists()) for key,path in paths.items()},
        software_only=True,serial_port_opened=False,upload_authorized=False,physical_checks='PENDING',
        SensorContract_ready=False,limitation='OS USB identity is not board/MCU/electrical verification. No candidate is selected automatically.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);args=parser.parse_args()
    result=inventory()
    with Path(args.output).open('x') as stream:json.dump(result,stream,indent=2)
    print('Read-only preflight: source match',result['release']['source_hashes_match'],
        'HEX checksum valid; USB serial candidates',result['USB_serial_candidates'],'physical verification PENDING')

if __name__=='__main__':main()
