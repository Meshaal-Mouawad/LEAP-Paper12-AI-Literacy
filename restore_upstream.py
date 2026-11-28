#!/usr/bin/env python3
"""Create a new working copy of a deposited archive and restore the exact upstream CSV.
Nothing is overwritten. Use --source-file for a previously downloaded copy.
"""
import argparse, hashlib, json, shutil, urllib.request
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--source-file',type=Path);a=p.parse_args()
src=a.data_dir.resolve();out=a.out.resolve();assert not out.exists() and src not in out.parents,'Use a new output directory outside the input tree'
m=json.loads((src/'ORIGINAL_PAYLOAD_MANIFEST.json').read_text());r=m['upstream_only'];raw=(a.source_file.read_bytes() if a.source_file else urllib.request.urlopen(r['url'],timeout=90).read())
assert len(raw)==r['bytes'] and hashlib.sha256(raw).hexdigest()==r['sha256'],'Upstream release does not match the archived hash; stop'
for name,record in m['files'].items():
    if name==r['path'] and not (src/name).exists():continue
    assert hashlib.sha256((src/name).read_bytes()).hexdigest()==record['sha256'],name
shutil.copytree(src,out);(out/r['path']).write_bytes(raw)
print('New working copy with verified upstream release:',out)
