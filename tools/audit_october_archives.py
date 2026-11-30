"""Read-only recursive ZIP/Office/PDF attachment audit for October recovery.

No member is extracted. Every member is fully streamed, CRC-checked by zipfile
and hashed. Documents are parsed from memory; large RF members stay streaming.
Outputs must be in a new directory outside input archives.
"""
from __future__ import annotations
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_SUFFIXES = {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz"}
DOCUMENT_SUFFIXES = {".docx", ".pptx", ".xlsx", ".docm", ".pptm", ".xlsm"}
INTEREST = re.compile(r"iridium_predict|43931|doppler|TLE|UTC|10[ /_-]30|1625|1626|capture|MATLAB", re.I)


def extended(path):
    value = str(Path(path).resolve())
    return "\\\\?\\" + value if os.name == "nt" else value


def hash_stream(stream):
    digest = hashlib.sha256()
    count = 0
    while block := stream.read(8 * 1024 * 1024):
        digest.update(block)
        count += len(block)
    return digest.hexdigest(), count


def discover(root):
    paths = []
    def fail(error):
        raise error
    for directory, dirs, files in os.walk(extended(root), onerror=fail):
        dirs[:] = sorted(n for n in dirs if n not in {".git", ".audit_dependencies", "__pycache__"})
        for name in sorted(files):
            if Path(name).suffix.lower() in ARCHIVE_SUFFIXES:
                value = os.path.join(directory, name)
                paths.append(Path(value[4:] if value.startswith("\\\\?\\") else value))
    return paths


class Auditor:
    def __init__(self, output):
        self.output = Path(output)
        self.rows, self.documents, self.mats, self.ole, self.pdf_metadata = [], [], [], [], []

    def document(self, label, text, kind):
        digest = hashlib.sha256(label.encode()).hexdigest()[:16]
        name = digest + ".txt"
        (self.output / name).write_text(text, encoding="utf-8")
        self.documents.append(dict(source=label, kind=kind, text_file=name,
            keyword_lines=[dict(line=i, text=line) for i, line in enumerate(text.splitlines(), 1)
                           if INTEREST.search(line)]))

    def payload(self, data, label, depth=0):
        if depth > 12:
            raise ValueError("Excessive nested container depth: " + label)
        suffix = Path(label).suffix.lower()
        if data.startswith(b"PK\x03\x04") or suffix in DOCUMENT_SUFFIXES or suffix == ".zip":
            with ZipFile(BytesIO(data)) as archive:
                self.container(archive, label, depth + 1)
        elif data.startswith(b"%PDF"):
            from pypdf import PdfReader
            from pypdf.errors import DependencyError
            reader = PdfReader(BytesIO(data))
            try:
                metadata = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
            except DependencyError as error:
                metadata = {"unavailable_reason": str(error)}
            self.pdf_metadata.append(dict(source=label, metadata=metadata, attachment_names=list(reader.attachments)))
            # Every PDF attachment is inspected, including reference libraries.
            for name in reader.attachments:
                for i, attachment in enumerate(reader.attachments[name]):
                    child = label + "!attachment/" + name + f"/{i}"
                    self.rows.append(dict(source=child, size=len(attachment), sha256=hashlib.sha256(attachment).hexdigest(), kind="pdf_attachment"))
                    self.payload(attachment, child, depth + 1)
            is_reference = any(part in label for part in ("/Resources/", "/Trade Study 2/", "/Potential Reading_Literature/", "/EKF Papers/"))
            if not is_reference:
                text = "\n".join(f"PAGE {i}\n" + (page.extract_text() or "") for i, page in enumerate(reader.pages, 1))
                self.document(label, text, "pdf_text")
        elif suffix in {".mat", ".fig"}:
            from scipy.io import whosmat
            self.mats.append(dict(source=label, header=data[:116].decode("ascii", errors="replace"), variables=whosmat(BytesIO(data))))
        elif data.startswith(b"\xd0\xcf\x11\xe0"):
            self.ole.append(dict(source=label, size=len(data), status="OLE compound payload requires stream inspection"))
        elif suffix in {".m", ".py", ".txt", ".csv", ".tle", ".json", ".ini", ".grc", ".parsed", ".xml", ".rels"}:
            # Credential files are inventoried/hashed but not disclosed.
            if "sltrack.ini" not in label.lower():
                self.document(label, data.decode("utf-8", errors="replace"), "source_or_text")

    def container(self, archive, label, depth=0):
        names = [info.filename for info in archive.infolist()]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate ZIP member name in " + label)
        office_text = []
        for info in archive.infolist():
            child = label + "!" + info.filename
            if info.is_dir():
                self.rows.append(dict(source=child, size=0, directory=True))
                continue
            suffix = Path(info.filename).suffix.lower()
            # Read small metadata/documents; stream all larger RF payloads.
            buffered = info.file_size <= 100 * 1024 * 1024 and suffix not in {".iq", ".ci16", ".wav"}
            if buffered:
                data = archive.read(info)
                digest, count = hashlib.sha256(data).hexdigest(), len(data)
            else:
                with archive.open(info) as stream:
                    digest, count = hash_stream(stream)
            if count != info.file_size:
                raise ValueError("Member length mismatch: " + child)
            self.rows.append(dict(source=child, size=count, sha256=digest,
                crc32=f"{info.CRC:08x}", fully_read=True, directory=False))
            if not buffered:
                if suffix in ARCHIVE_SUFFIXES | DOCUMENT_SUFFIXES | {".pdf", ".mat", ".fig"}:
                    raise ValueError("Large nested metadata container requires explicit streaming support: " + child)
                continue
            if info.filename.endswith(".xml") and (info.filename == "word/document.xml" or re.match(r"ppt/slides/slide\d+\.xml$", info.filename) or info.filename.startswith("xl/")):
                element = ET.fromstring(data)
                texts = ["".join(e.itertext()) for e in element.iter() if e.tag.endswith("}t") or e.tag.endswith("}v")]
                office_text.extend(["PART " + info.filename] + texts)
            # Inspect chart caches, custom XML, notes/comments, relationships and
            # property parts too: numerical evidence can hide outside slide text.
            else:
                self.payload(data, child, depth)
        if office_text:
            self.document(label, "\n".join(office_text), "office_xml_text")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/october_doppler_recovery/archive_scan_v3")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    audit = Auditor(args.output)
    originals, seen = [], {}
    for path in discover(ROOT):
        before = path.stat()
        with open(extended(path), "rb") as stream:
            digest, size = hash_stream(stream)
        label = str(path.relative_to(ROOT))
        item = dict(path=label, sha256=digest, size=size, mtime_ns=before.st_mtime_ns)
        originals.append(item)
        if digest in seen:
            item["same_archive_as"] = seen[digest]
            continue
        seen[digest] = label
        if path.suffix.lower() != ".zip":
            raise ValueError("Unsupported archive must be inspected explicitly: " + label)
        with ZipFile(extended(path)) as archive:
            audit.container(archive, label)
        print(label, "inspected", flush=True)
    for item in originals:
        path = ROOT / item["path"]
        with open(extended(path), "rb") as stream:
            digest, size = hash_stream(stream)
        if digest != item["sha256"] or size != item["size"] or path.stat().st_mtime_ns != item["mtime_ns"]:
            raise RuntimeError("Original archive changed: " + item["path"])
    result = dict(schema="honeywell.october-archive-audit/1", originals=originals,
                  members=audit.rows, documents=audit.documents, mat_variables=audit.mats,
                  pdf_metadata=audit.pdf_metadata, unresolved_ole=audit.ole, originals_unchanged=True, errors=[])
    (args.output / "scan.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{len(originals)} archives; {len(seen)} unique; {len(audit.rows)} recursive members; {len(audit.ole)} OLE payloads", flush=True)


if __name__ == "__main__":
    main()
