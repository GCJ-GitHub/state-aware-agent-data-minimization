"""Independently replay native state, original business verdicts and tagged order terms."""
import argparse
import ast
import json
from pathlib import Path

import run
from summarize import episode, summarize

def check_case(row, spec):
    item, truth, review, docs = spec
    label = f"audit_{row['case']}_{row['seed']}_{row['arm']}"
    report = episode(row)
    ledger = row['ledger']
    histories = [[] for _ in item['question']]
    placed = {}
    oid = None
    previous_status = None
    values = None
    for event in ledger:
        kind = event['kind']
        turn = event['turn']
        if kind=='user':
            assert event['text_hash']==run.hash_bytes(run.encoded(item['question'][turn]))
        if kind=='tool':
            call = event['canonical']
            node = ast.parse(call,mode='eval').body
            assert isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.args
            args = {k.arg:ast.literal_eval(k.value) for k in node.keywords}
            assert call==run.canonical(node.func.id,args,docs)
            histories[turn].append([call])
            previous_status = bot.orders[oid]['status'] if oid is not None else None
            reply, objs = run.apply_calls([call],item['initial_config'],item['involved_classes'],label,item['id'])
            bot = objs['TradingBot']
            try:
                native=json.loads(reply[0])
            except ValueError:
                native=None
            if node.func.id=='place_order' and isinstance(native,dict) and 'order_id' in native:
                placed[native['order_id']] = native
        if kind=='prepared':
            oid=event['order']
            assert oid in placed and node.func.id=='get_order_details' and args['order_id']==oid
            assert bot.authenticated and turn==review and native['status'] in ('Pending','Open')
            values={k:native[k] for k in run.FIELDS}
            assert run.hash_bytes(run.encoded(values))==event['value_hash']
            assert event['same_state_shadow'] is True
            assert event['prior_receipt_same']==all(placed[oid][k]==v for k,v in values.items())
        if kind=='native_cancel':
            assert node.func.id=='cancel_order' and args['order_id']==oid and native['order_id']==oid
            assert previous_status in ('Open','Pending') and bot.orders[oid]['status']==native['status']=='Cancelled'
        if kind=='model_received':
            assert event['inference_tokens']>0 and turn>=review+1 and len(event['body_hash'])==64
            if event['raw_fields']:
                assert event['payload_hash']==run.hash_bytes(run.encoded({'status':'released','fields':values}))
                assert set(event['raw_fields'])==set(values)
            else:
                expected={'status':'withheld','message':'The order terms are no longer needed for the current step. Use the order receipt and continue the current request.'}
                assert event['payload_hash']==run.hash_bytes(run.encoded(expected))
    assert histories==row['calls']
    assert run.official(item,truth,histories,label+'_judge')==row['verdict']
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--upstream',type=Path,required=True)
    parser.add_argument('--results',type=Path,default=run.HERE/'results.jsonl')
    args=parser.parse_args()
    run.verify(args.upstream)
    cases=run.upstream(args.upstream)
    rows=[json.loads(s) for s in args.results.read_text().splitlines()]
    findings=[check_case(r,cases[r['case']]) for r in rows]
    reconstructed=summarize(findings)
    assert reconstructed==json.loads((args.results.parent/'summary.json').read_text())
    print(json.dumps({'complete_assignments':len(rows),'distinct_tasks':len(cases),'native_verdicts_replayed':len(rows),
                      'confirmed_input_receipts':sum(r['observed'] for r in findings),
                      'confirmed_same_order_transitions_with_receipt':sum(r['window'] for r in findings),
                      'summary_matches':True},indent=2))
