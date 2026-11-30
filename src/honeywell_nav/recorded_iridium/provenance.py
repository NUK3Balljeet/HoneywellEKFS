"""Streaming fingerprints and append-only, content-addressed JSON snapshots."""

import hashlib
import json
from pathlib import Path


def sha256_stream(stream, chunk_bytes=1024*1024):
    if isinstance(chunk_bytes, bool) or not isinstance(chunk_bytes, int) or not 1 <= chunk_bytes <= 8*1024*1024:
        raise ValueError("hash chunks must be 1..8388608 bytes")
    digest = hashlib.sha256()
    size = 0
    while block := stream.read(chunk_bytes):
        digest.update(block)
        size += len(block)
    return digest.hexdigest(), size


def file_fingerprint(path):
    path = Path(path)
    before = path.stat()
    with path.open("rb") as stream:
        digest, size = sha256_stream(stream)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or size != after.st_size:
        raise RuntimeError("source changed during fingerprinting")
    return {"path": path.name, "verified_absolute_path": str(path.resolve()),
            "size_bytes": size, "sha256": digest, "mtime_ns": after.st_mtime_ns,
            "hash_scope": "complete_file", "access": "read_only"}


def write_snapshot(directory, document):
    """Create exclusively; never replace any existing snapshot (even identical).

    Content address detects tampering, not a signature/authentication of the
    acquisition. Filesystem administrators can still edit files: verify on read.
    Revised evidence belongs in a NEW content-addressed snapshot.
    """
    raw = (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False,
                      allow_nan=False)+"\n").encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/f"manifest-{digest}.json"
    with path.open("xb") as output:
        output.write(raw)
    return path


def load_snapshot(path):
    path = Path(path)
    raw = path.read_bytes()
    expected = "manifest-"+hashlib.sha256(raw).hexdigest()+".json"
    if path.name != expected:
        raise ValueError("manifest content address mismatch")
    return json.loads(raw)
