"""Reproduce both benchmark checks from anonymous delivery only."""
from pathlib import Path
import tempfile, shutil, hashlib, json, subprocess, sys
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
M=json.loads((B/'REVIEWER_INPUT_MANIFEST_v1.1.json').read_text())
assert sha(B/'FREEZE_RECEIPT.json')==M['original_freeze_sha256']
frozen=json.loads((B/'FREEZE_RECEIPT.json').read_text())['files']
by_path={x['path']:x['sha256'] for x in M['files']}
excluded={x['path']:x['sha256'] for x in M['original_freeze_entries_not_distributed']}
assert set(by_path).isdisjoint(excluded)
for x in frozen:assert (by_path.get(x['path']) or excluded.get(x['path']))==x['sha256'],x['path']
for x in M['files']:assert sha(B/x['path'])==x['sha256'],x['path']
with tempfile.TemporaryDirectory(prefix='reviewer_benchmark_') as d:
    t=Path(d)/'benchmark';shutil.copytree(B,t)
    for f in ('factual_gate_results.json','ai_comparison.json'):(t/'results'/f).unlink(missing_ok=True)
    cmds=[[sys.executable,str(t/'run_factual_calculation_reviewer_v1_1.py')],[sys.executable,str(t/'compare_ai_run_reviewer_v1_1.py'),'--run',str(t/'results/blind_ai_scoring_run1.json')]]
    runs=[]
    for cmd in cmds:
        p=subprocess.run(cmd,cwd=t,capture_output=True,text=True,check=True)
        runs.append({'script':Path(cmd[1]).name,'exit_code':p.returncode,'stdout':p.stdout})
    f=json.loads((t/'results/factual_gate_comparison.json').read_text());a=json.loads((t/'results/ai_comparison.json').read_text())
    assert f==json.loads((B/'results/factual_gate_comparison.json').read_text())
    assert a==json.loads((B/'results/ai_comparison.json').read_text())
    print(json.dumps({'identity':'Anonymous reviewer rerun; original archived evidence unchanged','source_states':f['source_state_count'],'source_states_matched':f['matched'],'component_matches':a['component_matches'],'quote_check':a['literal_source_trace_check'],'exact_output_equality':True,'original_freeze_sha256':M['original_freeze_sha256'],'reviewer_manifest_sha256':sha(B/'REVIEWER_INPUT_MANIFEST_v1.1.json'),'executions':runs},indent=2))
