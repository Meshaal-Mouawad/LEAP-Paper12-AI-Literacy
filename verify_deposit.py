#!/usr/bin/env python3
"""Read-only checks on existing deposited evidence. No new ratings or experiments."""
import argparse, csv, hashlib, json, math
from pathlib import Path
from collections import Counter, defaultdict
from statistics import mean
p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,default=Path(__file__).resolve().parent);a=p.parse_args();root=a.data_dir.resolve()
m=json.loads((root/'ORIGINAL_PAYLOAD_MANIFEST.json').read_text()); upstream=m['upstream_only']['path']
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
for name,record in m['files'].items():
    if name==upstream and not (root/name).is_file(): continue
    assert (root/name).is_file(),name
    assert sha(root/name)==record['sha256'] and (root/name).stat().st_size==record['bytes'],name
v=root/'validation';sec=v/'p4_secondary';b=v/'p4_benchmark';rating=v/'p6_rater_review'/'returned_original'
rows=list(csv.DictReader((sec/'row_coding.csv').open(newline='')))
assert len(rows)==17493 and len({r['participant_id'] for r in rows})==547
results=json.loads((sec/'results.json').read_text());metrics={}
boot=list(csv.DictReader((sec/'bootstrap_replicates.csv').open(newline='')));assert len(boot)==5000
def percentile(x,q):
    x=sorted(x);i=(len(x)-1)*q;j=math.floor(i);k=math.ceil(i);return x[j]+(x[k]-x[j])*(i-j)
for metric in ('correct_adoption','correct_retention'):
    eligible=[r for r in rows if r['opportunity_type']==metric];by=defaultdict(list)
    for r in eligible:by[r['participant_id']].append(int(r['conditional_success']))
    calc={'trial_successes':sum(sum(x) for x in by.values()),'trial_opportunities':len(eligible),'eligible_participants':len(by),'participant_mean':mean(mean(x) for x in by.values()),'bootstrap_ci95':[percentile([float(r[metric]) for r in boot],q) for q in (.025,.975)]}
    saved=results['conditional_metrics'][metric]
    for k,val in calc.items():
        if k=='bootstrap_ci95':assert all(abs(x-y)<1e-12 for x,y in zip(val,saved[k]))
        else:assert abs(val-saved[k])<1e-12
    metrics[metric]=calc
key={x['record_id']:x for x in json.loads((b/'oracle/expected_labels.json').read_text())['labels']};assert len(key)==72 and len({r['packet_id'] for r in key.values()})==12
counts=Counter((r['A'],r['P'],r['overall']) for r in key.values());assert counts=={('pass','pass','pass'):24,('pass','breach','breach'):24,('pass','unobservable','unobservable'):12,('breach','pass','breach'):12}
fields=('A','P','overall');ref={};allratings={}
for label in 'ABCD':
    records=json.loads((rating/f'Rater_{label}.json').read_text())['ratings'];assert len(records)==len(key)==72 and {r['record_id'] for r in records}==set(key)
    rr={r['record_id']:r for r in records};allratings[label]=rr
    ref[label]={k:sum(rr[i][k]==key[i][k] for i in key) for k in fields};ref[label]['joint']=sum(all(rr[i][k]==key[i][k] for k in fields) for i in key)
    assert ref[label]['joint']==(72 if label=='B' else 71) and ref[label]['A']==72
unanimous={k:sum(len({r[i][k] for r in allratings.values()})==1 for i in key) for k in fields};assert unanimous=={'A':72,'P':71,'overall':71}
print(json.dumps({'archived_payloads_verified':len(m['files'])-int(not (root/upstream).exists()),'upstream_in_directory':(root/upstream).exists(),'coded_rows':len(rows),'participants':547,'conditional_metrics':metrics,'benchmark_reference_counts':{'/'.join(k):val for k,val in counts.items()},'fresh_rating_records':288,'reference_agreement':ref,'unanimous_agreement':unanimous},indent=2))
