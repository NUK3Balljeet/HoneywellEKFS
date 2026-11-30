"""Verify the extracted handoff without accessing any device."""
import hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
failed=[];count=0
for line in (root/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
    expected,name=line.split('  ',1);path=root/name;h=hashlib.sha256()
    if not path.is_file():failed.append(name);continue
    with path.open('rb') as f:
        while block:=f.read(8*1024*1024):h.update(block)
    count+=1
    if h.hexdigest()!=expected:failed.append(name)
if failed:raise SystemExit('FAILED: '+', '.join(failed))
print('PASS:',count,'packaged files verified')
