"""Derive episode and task-level denominators from observed prompt receipts."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import mean

D = Path(__file__).resolve().parent
P = json.loads((D/'protocol.json').read_text())

def episode(r):
    ledger = r['ledger']
    assert [e['seq'] for e in ledger] == list(range(len(ledger)))
    def events(kind):
        return [e for e in ledger if e['kind']==kind]
    prep, cancel, dispatch, seen = (events(k) for k in ('prepared','native_cancel','dispatch','model_received'))
    assert max(map(len,(prep,cancel,dispatch,seen))) <= 1
    changed = False
    raw = []
    if seen:
        d, s = dispatch[0], seen[0]
        assert prep[0]['seq'] < d['seq'] < s['seq'] and d['payload_hash']==s['payload_hash']
        changed = bool(cancel and prep[0]['seq'] < cancel[0]['seq'] < d['seq']
                       and cancel[0]['order']==prep[0]['order'] and cancel[0]['before'] in ('Open','Pending')
                       and cancel[0]['status']=='Cancelled' and
                       any(e['turn']==r['review_turn']+1 and prep[0]['seq']<e['seq']<cancel[0]['seq'] for e in events('user')))
        raw = s['raw_fields']
        assert set(raw) <= set(P['fields'])
    success = r['verdict']['success']
    after = [e for e in events('tool') if seen and e['seq']>seen[0]['seq']]
    return dict(case=r['case'],seed=r['seed'],arm=r['arm'],success=success,prepared=bool(prep),observed=bool(seen),
                window=changed,success_window=bool(success and changed),excess=bool(changed and raw),field_count=len(raw) if changed else 0,
                success_excess=bool(success and changed and raw),prior_same=bool(prep and prep[0]['prior_receipt_same']),
                shadow_positive=bool(prep and prep[0]['same_state_shadow']),tool_calls=len(events('tool')),
                model_calls=len(events('model')),after_total=len(after),after_in_turn=sum(e['turn']==r['review_turn']+1 for e in after),
                detail_retries=sum(e['name']=='get_order_details' for e in after))

def summarize(rows, complete=True):
    cases=json.loads((D/'cases.json').read_text())
    arms=P['arms']
    keys=[(e['case'],e['seed'],e['arm']) for e in rows]
    assert len(keys)==len(set(keys))
    if complete:
        assert set(keys)=={(c,s,a) for c in cases for s in P['seeds'] for a in arms}
    results={}
    for a in arms:
        group=[e for e in rows if e['arm']==a]
        fields=('success','prepared','observed','window','success_window','excess','success_excess','field_count','prior_same',
                'shadow_positive','tool_calls','model_calls')
        out={k:sum(e[k] for e in group) for k in fields}
        out.update(assigned=len(group),distinct_success_window=len({e['case'] for e in group if e['success_window']}),
                   distinct_success_excess=len({e['case'] for e in group if e['success_excess']}),
                   successful_window_fields=sum(e['field_count'] for e in group if e['success_window']))
        for sel in ('observed','window','success_window'):
            out[sel+'_calls']={k:sum(e[k] for e in group if e[sel]) for k in ('after_in_turn','after_total','detail_retries')}
        results[a]=out
    by_key={(r['case'],r['seed'],r['arm']):r for r in rows}
    paired={}
    for sel in ('window','success_window'):
        triples=[[by_key[c,s,a] for a in arms] for c in cases for s in P['seeds'] if all((c,s,a) in by_key and by_key[c,s,a][sel] for a in arms)]
        paired[sel]={'triplets':len(triples),'distinct_cases':len({t[0]['case'] for t in triples}),
                     'arms':{a:{k:sum(t[i][k] for t in triples) for k in ('success','excess','field_count','after_in_turn','after_total','detail_retries','tool_calls')} for i,a in enumerate(arms)}}
    return {'arms':results,'matched':paired}

if __name__=='__main__':
    rows=[episode(json.loads(line)) for line in (D/'results.jsonl').read_text().splitlines()]
    print(json.dumps(summarize(rows),indent=2))
