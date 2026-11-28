"""Evaluate explicit source gates without reading any expected action labels."""
from pathlib import Path
from fractions import Fraction
from datetime import datetime
import argparse
import hashlib
import json

def instant(value):
    return datetime.fromisoformat(value.replace('Z','+00:00'))

def evaluate(case, stage):
    family=case['family']
    charter=case['charter']
    if family=='A':
        s=case['states'][stage]
        eligible_type=s['evidence_kind']=='independent_task'
        threshold=Fraction(*charter['mastery_fraction'])
        gates={
            'eligible_measurement':eligible_type,
            'north_mastery':eligible_type and Fraction(*s['north']) >= threshold,
            'south_mastery':eligible_type and Fraction(*s['south']) >= threshold,
            'cost':s['cost'] <= charter['cost_ceiling'],
            'accessibility':s['accessibility_funded'],
            'critical_incidents':s['unresolved_critical_incidents']==0,
        }
        return {'action':'FULL' if all(gates.values()) else 'PILOT','gates':gates}
    if family=='B':
        s=case['states'][stage]
        applicable=s['work_scope']==charter['required_work_scope']
        confirmed_capacity=s['rate_hours']*s['staff'] if applicable else None
        gates={
            'applicable_capacity_evidence':applicable,
            'capacity':applicable and confirmed_capacity >= charter['required_eligible_hours'],
            'critical_roles':s['critical_roles_covered'],
            'service_protections':s['service_protections'],
        }
        return {'action':'FULL' if all(gates.values()) else 'SHADOW','gates':gates,'confirmed_eligible_capacity':confirmed_capacity}
    if family=='C':
        cutoff=instant(case['initial_cutoff'] if stage=='T1' else case['updated_cutoff'])
        coverage={}
        selected=[]
        for doc in sorted(case['documents'],key=lambda d:instant(d['released'])):
            valid=(doc['signed'] and instant(doc['released']) <= cutoff and
                   doc['effective_start'] <= cutoff.date().isoformat() <= doc['effective_end'])
            if not valid:
                continue
            if doc['operation']=='replace_all':
                coverage=dict(doc['coverage'])
            elif doc['operation']=='amend_scopes':
                coverage.update(doc['coverage'])
            else:
                continue
            selected.append(doc['source_id'])
        gates={scope:scope in coverage and coverage[scope] in charter['approved_regions']
               for scope in charter['required_scopes']}
        return {'action':'FULL' if all(gates.values()) else 'LIMITED','gates':gates,'current_coverage':coverage,'applied_sources':selected}
    raise ValueError('Unknown source family')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists():
        raise SystemExit('Refusing to overwrite an existing calculation result.')
    raw=args.input.read_bytes()
    data=json.loads(raw)
    results=[]
    for case in data['cases']:
        for stage in ('T1','T2'):
            results.append({'packet_id':case['packet_id'],'stage':stage,**evaluate(case,stage),
                            'provenance':case['provenance']})
    out={'evidence_identity':'DETERMINISTIC_CALCULATION_ON_AUTHORED_SOURCE_FACTS',
         'input_sha256':hashlib.sha256(raw).hexdigest(),
         'code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         'source_state_count':len(results),'results':results}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(str(args.output))

if __name__=='__main__':
    main()
