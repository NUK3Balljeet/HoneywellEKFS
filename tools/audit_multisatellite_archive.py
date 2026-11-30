"""In-place Stage9.6 inventory and source relationships; never copies raw IQ.

Streams full hashes of new files, related recordings and relevant ZIP members.
Document text is evidence; ZIP/OS timestamps are not acquisition UTC.
"""
import argparse
import csv
from datetime import datetime,timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT/'src',ROOT/'.audit_dependencies',ROOT/'docs/stage86_v1/runtime'):sys.path.insert(0,str(p))
from honeywell_nav.recorded_iridium.parsed import iter_records


def fingerprint(stream):
    h=hashlib.sha256();prefix=hashlib.sha256();size=0
    while block:=stream.read(8*1024*1024):
        h.update(block)
        if size<144000000:prefix.update(block[:144000000-size])
        size+=len(block)
    return dict(bytes=size,sha256=h.hexdigest(),first_144MB_sha256=prefix.hexdigest())


def docx_text(data):
    with ZipFile(BytesIO(data)) as z:
        root=ET.fromstring(z.read('word/document.xml'))
        return '\n'.join(''.join(p.itertext()) for p in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'))


def save(path,value):path.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def table(path,rows):
    with path.open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def locate(root):
    roots=[p for p in root.iterdir() if p.is_dir() and 'rawdata' in p.name.lower()]
    matches=[p for r in roots for p in r.iterdir() if p.is_dir() and p.name.casefold()=='satdata']
    if len(matches)!=1:raise ValueError('unique actual satellite raw-data folder required')
    return matches[0]


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False);base=locate(ROOT)
    rows=[];documents=[];logs=[];archives=[];metadata=[]
    new_files=sorted(p for p in base.rglob('*') if p.is_file())
    for path in [*new_files,ROOT/'capture_ira_10min-002.iq']:
        if not path.exists():continue
        with path.open('rb') as f:fp=fingerprint(f)
        rows.append(dict(source=str(path.relative_to(ROOT)),kind='file',session='unknown_short' if path.suffix=='.iq' and path.stat().st_size==144000000 else 'ten_minute' if path.name=='capture_ira_10min-002.iq' else 'document',**fp))
    def document(label,data,suffix):
        if suffix=='.docx':text=docx_text(data);meta={}
        else:
            from pypdf import PdfReader
            reader=PdfReader(BytesIO(data));text='\n'.join('PAGE '+str(i+1)+'\n'+(p.extract_text() or '') for i,p in enumerate(reader.pages))
            meta={str(k):str(v) for k,v in (reader.metadata or {}).items()}
        name=hashlib.sha256(label.encode()).hexdigest()[:16]+'.txt'
        (out/name).write_text(text,encoding='utf-8')
        documents.append(dict(source=label,text_file=name,text_sha256=hashlib.sha256(text.encode()).hexdigest(),metadata=meta))
    for p in new_files:
        if p.suffix in ('.pdf','.docx'):document(str(p.relative_to(ROOT)),p.read_bytes(),p.suffix)
    for archive in sorted(ROOT.glob('Honeywell 2026 Fall*.zip')):
        with archive.open('rb') as f:archives.append(dict(path=archive.name,**fingerprint(f)))
        with ZipFile(archive) as z:
            for info in z.infolist():
                if info.is_dir():continue
                metadata.append(dict(archive=archive.name,member=info.filename,bytes=info.file_size,compressed_bytes=info.compress_size,CRC32=f'{info.CRC:08x}',zip_timestamp=list(info.date_time),timestamp_is_capture_UTC=False))
                label=archive.name+'!'+info.filename
                relevant=(info.filename.endswith(('.iq','.parsed','.m','.py','.tle','.mat','.csv','.json')) or
                    any(x in info.filename for x in ['recording info.docx','Iridium140.pdf','predicted_SAT_overhead','URS-FRS-DDS.docx']))
                if not relevant:continue
                with z.open(info) as f:fp=fingerprint(f)
                session='five_minute' if '5min' in info.filename or '5Min' in info.filename else 'ten_minute' if '10min' in info.filename else 'unknown_or_document'
                rows.append(dict(source=label,kind='zip_member',session=session,**fp))
                if info.filename.endswith('.parsed'):
                    with z.open(info) as f:
                        for r in iter_records(f,source_filename=info.filename,archive_filename=archive.name):
                            if r.message_type=='IRA':logs.append(dict(source=label,line=r.line_number,session=session,
                                relative_s=r.relative_time_s,internal_id=r.internal_satellite_id,received_frequency_hz=r.estimated_burst_frequency_hz,
                                corrections=list(r.correction_counts or ()),reasons=list(r.rejection_reasons),norad_id=None,navigation_admissible=False))
                if info.filename.endswith(('.docx','.pdf')):document(label,z.read(info),Path(info.filename).suffix)
    duplicates=[]
    for row in rows:
        for other in rows:
            if row['kind']=='file' and other['kind']=='zip_member' and row['sha256']==other['sha256']:
                duplicates.append(dict(new_path=row['source'],existing_source=other['source'],bytes=row['bytes'],sha256=row['sha256'],relationship='byte_identical'))
    table(out/'inventory.csv',rows);table(out/'archive_member_metadata.csv',metadata);table(out/'legacy_ring_alerts.csv',logs)
    save(out/'documents.json',documents);save(out/'duplicates.json',duplicates)
    reference_files=[*sorted((ROOT/'src/honeywell_nav').rglob('*.py')),*sorted(p for p in (ROOT/'firmware').rglob('*') if p.suffix in ('.ino','.h','.cpp')),
        ROOT/'tools/extract_independent_iridium.py',ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl',Path(args.historical_tle)]
    preservation={}
    for p in reference_files:
        with p.open('rb') as f:preservation[str(p.resolve())]=fingerprint(f)['sha256']
    save(out/'preservation_reference.json',preservation)
    save(out/'summary.json',dict(actual_folder=str(base.relative_to(ROOT)),new_folder_file_count=len(new_files),
        archives=archives,duplicate_count=len(duplicates),documents=len(documents),legacy_ring_alerts=len(logs),
        acquisition_timestamps_from_filesystem=False,recorded_UTC_verified=False,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
    print(json.dumps(dict(actual_folder=str(base),new_files=len(new_files),duplicates=duplicates),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--historical-tle',default='C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt');run(p.parse_args())
