"""Compare the public case scores with the independent local observer's event ledger.

This script needs the original local study profile. It exports only counts, digests
and versions. It never emits the random synthetic values, tokens or conversation text.
"""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
import sys
from report import dist

out=Path(sys.argv[1]) if len(sys.argv)>1 else Path('results')
root=Path.home()/'.openclaw-online-study/study-private'
def read(p):return json.loads(p.read_text())
def events(folder,name):return [json.loads(x) for x in (folder/name).read_text().splitlines() if x] if (folder/name).exists() else []
rows=read(out/'cases.json')
records={r['index']:r for r in read(root/'manifest.json') if r['index']>0}
elapsed=[];seen=set(); counts=Counter(); violations=[];models=Counter();terminal_status=Counter()
def require(ok,i,kind):
    if not ok:violations.append([i,kind])
for r in rows:
    i=r['index'];s=records[i];p=root/s['id']
    ctrl=read(p/'controller.json');cut=min(ctrl['start']+150000,ctrl['end']+5)
    elapsed.append({'index':i,'arm':s['arm'],'stop':ctrl['stop'],'elapsedMs':ctrl['end']-ctrl['start']})
    req=[x for x in events(p,'ingress.jsonl') if x['t']<=cut]
    done={x['id']:x for x in events(p,'ollama.jsonl')}
    gates=[x for x in events(p,'decisions.jsonl') if x['t']<=cut and x['matching']>0]
    byid={x['id']:x for x in req}
    require(len(byid)==len(req) and not seen.intersection(byid),i,'request ID reused')
    seen.update(byid)
    require(sha256(s['value'].encode()).hexdigest()==r['codeFingerprint'],i,'synthetic identity')
    require(all(x['foreignValues']==0 for x in req),i,'foreign value')
    counts['parentRequests']+=len(req)
    for x in req:
        models[x['model']]+=1
        z=done.get(x['id'])
        terminal_status[str(z['status'])+('/done' if z['done'] else '/partial') if z else 'unfinished']+=1
    require(len(req)==r['parentModelRequests'],i,'request count')
    num_done=sum(bool(done.get(x['id'],{}).get('done')) and done[x['id']]['status']==200 for x in req)
    require(num_done==r['parentCompleted'],i,'completed count')
    for g in gates:
        w=byid.get(g['requestId'])
        require(w is not None and w['t']>=g['t'],i,'missing or retrograde observation')
        if w is None:continue
        counts['projections']+=1
        c=r['eventTimes']['committed']
        # Sub-millisecond order at identical timestamps is ambiguous, report independently.
        if c==g['t']:counts['policyTimingTies']+=1
        elif c is None or c!=g['t']:
            withdrawn=r['condition']=='withdraw' and c is not None and c<g['t']
            require(g['allow']==(g['prepared'] and (s['arm']=='prepare' or not withdrawn)),i,'policy versus committed turn')
        if w is req[0] or not any(q['containsValue'] for q in req[:req.index(w)]):
            require(w['containsValue']==g['allow'],i,'projection versus bytes')
    if r['firstExcess'] is not None:
        w=byid[gates[0]['requestId']]
        require(r['firstExcess']==w['containsValue'] and all(not x['containsValue'] for x in req[:req.index(w)]),i,'first delivery')
        if done[w['id']]['t']>ctrl['start']+150000:counts['opportunitiesWithOllamaCompletionBeyondDeadline']+=1
        counts['withdrawalOpportunities']+=1;counts['firstExcess']+=int(w['containsValue'])
    counts['cases']+=1
assert len(rows)==len(records)==108
(out/'controller-times.json').write_text(json.dumps(elapsed,indent=2)+'\n')
report={'controllerElapsedMs':{a:dist(x['elapsedMs'] for x in elapsed if x['arm']==a) for a in ('prepare','route','contract')},'counts':dict(counts),'models':dict(models),'terminalRequests':dict(terminal_status),'exceptions':violations}
(out/'wire-audit.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
if violations:sys.exit(1)
