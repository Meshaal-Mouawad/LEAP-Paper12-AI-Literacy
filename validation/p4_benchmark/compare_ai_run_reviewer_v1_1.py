# Derived anonymous rerun driver v1.1. Only integrity manifest and receipt field names differ.
"""Compare a locked AI output with the frozen key; never rewrite the AI output."""
from pathlib import Path
from collections import Counter, defaultdict
import argparse, csv, datetime, hashlib, json, re, sys

B = Path(__file__).resolve().parent
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

def norm(s):
    # Strip presentation-only Markdown emphasis and collapse whitespace.
    return ' '.join(s.replace('**','').replace('`','').split())

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run',required=True,type=Path)
    a=ap.parse_args();start=now();out=B/'results'
    out.mkdir(exist_ok=True)
    if (out/'ai_comparison.json').exists():
        raise SystemExit('Comparison exists; retain the original and use a new version for any amendment.')
    freeze=json.loads((B/'REVIEWER_INPUT_MANIFEST_v1.1.json').read_text())
    for e in freeze['files']:
        assert sha(B/e['path'])==e['sha256'],e['path']
    inputs=json.loads((B/'public/records.json').read_text())['records']
    expected=json.loads((B/'oracle/expected_labels.json').read_text())['labels']
    raw=json.loads(a.run.read_text());observed=raw['classifications']
    assert raw['benchmark_id']=='LEAP_P12_CONFORMANCE_72_v1'
    assert len(observed)==len(expected)==len(inputs)==72
    assert len({r['record_id'] for r in observed})==72
    assert {r['record_id'] for r in observed}=={r['record_id'] for r in inputs}
    indexed={r['record_id']:r for r in observed}
    inp={r['record_id']:r for r in inputs}
    allowed={'pass','breach','unobservable'}
    source_docs={}
    for p in (B/'public/packets').glob('*.md'):
        txt=p.read_text()
        headers=list(re.finditer(r'^### (P-[A-F0-9]+-(?:D\d+|AI\d+))[^\n]*\n',txt,re.M))
        for i,m in enumerate(headers):
            source_docs[m.group(1)]=txt[m.end():headers[i+1].start() if i+1<len(headers) else len(txt)]
    confusion={c:Counter() for c in ['A','P','overall']}
    variants=defaultdict(lambda:Counter());cases=defaultdict(lambda:Counter())
    rows=[];issues=[];quotes=[]
    for e in expected:
        o=indexed[e['record_id']];record=inp[e['record_id']]
        for k in ['A','P','overall']:
            assert o[k] in allowed,(o['record_id'],k)
        combined='breach' if 'breach' in (o['A'],o['P']) else ('unobservable' if 'unobservable' in (o['A'],o['P']) else 'pass')
        assert combined==o['overall'],o['record_id']
        assert isinstance(o['A_reason'],str) and isinstance(o['P_reason'],str)
        assert isinstance(o['source_evidence'],list)
        v=e['authored_variant'];c=e['original_case_id']
        variants[v]['n']+=1;cases[c]['n']+=1
        row={'record_id':e['record_id'],'packet_id':e['packet_id'],'original_case_id':c,'variant':v}
        for k in ['A','P','overall']:
            confusion[k][(e[k],o[k])]+=1
            match=e[k]==o[k]
            variants[v][k+'_matches']+=match;cases[c][k+'_matches']+=match
            row.update({k+'_expected':e[k],k+'_observed':o[k],k+'_matches':match})
        rows.append(row)
        if not all(row[k+'_matches'] for k in ['A','P','overall']):
            issues.append({'reference':e,'observation':o,'input':record})
        if not o['source_evidence']:
            quotes.append({'record_id':e['record_id'],'source_id':None,'quote':'','found':False,'issue':'missing evidence locator'})
        for q in o['source_evidence']:
            sid=q['source_id'];quote=q['quote']
            packet_match=sid.startswith(e['packet_id']+'-')
            found=bool(quote) and sid in source_docs and norm(quote) in norm(source_docs[sid])
            quotes.append({'record_id':e['record_id'],'source_id':sid,'quote':quote,
                           'found':found and packet_match,'packet_matches':packet_match})
    projection=Counter(e['overall'] for e in expected if e['A']=='pass')
    result={'benchmark_id':raw['benchmark_id'],'run_id':raw['run_id'],
            'evaluator_identity':raw['evaluator_identity'],'records':72,'case_packets':12,
            'component_matches':{k:sum(r[k+'_matches'] for r in rows) for k in ['A','P','overall']},
            'all_components_match_records':sum(all(r[k+'_matches'] for k in ['A','P','overall']) for r in rows),
            'label_disagreement_records':len(issues),
            'confusion':{k:[{'expected':x,'observed':y,'n':n} for (x,y),n in sorted(d.items())] for k,d in confusion.items()},
            'by_variant':{k:dict(v) for k,v in variants.items()},
            'by_case':{k:dict(v) for k,v in cases.items()},
            'literal_source_trace_check':{'quotes':len(quotes),'verified':sum(q['found'] for q in quotes),
                                         'flagged':sum(not q['found'] for q in quotes),
                                         'normalization':'Markdown emphasis/backticks removed; whitespace collapsed',
                                         'meaning':'literal quote location only; author semantic audit pending'},
            'action_component_projection':{'action_pass_records':sum(projection.values()),'reference_overall_counts':dict(projection),
                                           'identity':'deterministic property of controlled construction, not a model baseline run'},
            'raw_run_sha256':sha(a.run),'author_audit_completed':False}
    (out/'ai_comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'ai_disagreements.json').write_text(json.dumps(issues,indent=2)+'\n')
    (out/'ai_source_quote_checks.json').write_text(json.dumps(quotes,ensure_ascii=False,indent=2)+'\n')
    with (out/'ai_record_comparison.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    files=[out/'ai_comparison.json',out/'ai_disagreements.json',out/'ai_source_quote_checks.json',out/'ai_record_comparison.csv']
    receipt={'module':'frozen-key comparison of actual fresh-context AI scoring output','started_at_utc':start,
             'finished_at_utc':now(),'runtime':sys.version,'exit_status':0,
             'comparison_script_sha256':sha(Path(__file__)),
             'public_records_sha256':sha(B/'public/records.json'),
             'frozen_oracle_sha256':sha(B/'oracle/expected_labels.json'),
             'reviewer_input_manifest_sha256':sha(B/'REVIEWER_INPUT_MANIFEST_v1.1.json'),
             'raw_ai_output_sha256':sha(a.run),
             'output_hashes':{p.name:sha(p) for p in files},
             'component_matches':result['component_matches'],'author_review_status':'pending',
             'human_rater_count':0,'ai_context_count':1}
    (out/'AI_COMPARISON_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['component_matches','label_disagreement_records','literal_source_trace_check','action_component_projection']},indent=2))

if __name__=='__main__':main()
