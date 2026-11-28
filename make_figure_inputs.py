#!/usr/bin/env python3
"""Recreate the three exact-evidence figure input bundles in a separate directory."""
import argparse, json, hashlib, base64
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();root=a.data_dir.resolve();out=a.out.resolve();assert not out.exists() and root not in out.parents
m=json.loads((root/'ORIGINAL_PAYLOAD_MANIFEST.json').read_text());bundles={}
for group,names in m['groups'].items():
    entries=[]
    for name in names:
        raw=(root/name).read_bytes();h=hashlib.sha256(raw).hexdigest();assert h==m['files'][name]['sha256'],name
        entries.append({'path':name,'sha256':h,'utf8_base64':base64.b64encode(raw).decode('ascii')})
    bundles[group]={'format':'UTF-8 file bundle, Base64 preserves exact bytes','files':entries}
out.mkdir(parents=True)
for name,bundle in bundles.items():(out/name).write_text(json.dumps(bundle,indent=2)+'\n')
print('Reconstructed figure inputs:',out)
