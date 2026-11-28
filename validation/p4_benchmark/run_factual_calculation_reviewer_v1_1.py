# Derived anonymous rerun driver v1.1. Only integrity manifest and receipt field names differ.
"""Execute frozen typed-fact rules, then compare to the separately stored key."""
from pathlib import Path
import datetime, hashlib, json, subprocess, sys

B = Path(__file__).resolve().parent
O = B / 'results'
O.mkdir(exist_ok=True)
stamp = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
freeze = json.loads((B/'REVIEWER_INPUT_MANIFEST_v1.1.json').read_text())
for entry in freeze['files']:
    assert sha(B/entry['path']) == entry['sha256'], entry['path']
start = stamp()
cmd = [sys.executable, str(B/'design/evaluate_factual_gates.py'),
       '--input', str(B/'design/factual_gate_inputs.json'),
       '--output', str(O/'factual_gate_results.json')]
run = subprocess.run(cmd, text=True, capture_output=True)
if run.returncode:
    raise RuntimeError(run.stderr)
computed = json.loads((O/'factual_gate_results.json').read_text())
expected = json.loads((B/'oracle/factual_gate_expected.json').read_text())
lookup = {(c['packet_id'], t):c[t] for c in expected['cases'] for t in ['T1','T2']}
comparison = []
for r in computed['results']:
    key=(r['packet_id'],r['stage'])
    comparison.append({'packet_id':key[0], 'stage':key[1], 'observed':r['action'],
                       'expected':lookup[key], 'matches':r['action']==lookup[key]})
result={'source_state_count':len(comparison),'matched':sum(x['matches'] for x in comparison),
        'disagreements':[x for x in comparison if not x['matches']], 'comparison':comparison}
(O/'factual_gate_comparison.json').write_text(json.dumps(result,indent=2)+'\n')
receipt={'module':'P4 deterministic source-state gate calculation','started_at_utc':start,
         'finished_at_utc':stamp(),'exit_status':run.returncode,'command':cmd,
         'runtime':sys.version,'reviewer_input_manifest_sha256':sha(B/'REVIEWER_INPUT_MANIFEST_v1.1.json'),
         'runner_sha256':sha(Path(__file__)),
         'input_sha256':sha(B/'design/factual_gate_inputs.json'),
         'calculator_sha256':sha(B/'design/evaluate_factual_gates.py'),
         'expected_action_key_sha256':sha(B/'oracle/factual_gate_expected.json'),
         'output_hashes':{p.name:sha(p) for p in [O/'factual_gate_results.json',O/'factual_gate_comparison.json']},
         'calculator_reads_expected_key':False,'source_state_count':len(comparison),
         'exact_matches':result['matched'],'author_audit_completed':False,
         'evidence_identity':'explicit-rule computation on authored source facts'}
(O/'FACTUAL_EXECUTION_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({'source_states':len(comparison),'matches':result['matched'],'errors':result['disagreements']}))
