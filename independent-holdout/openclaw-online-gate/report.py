"""Produce task-level counts, paired comparisons and timing distributions from public case scores."""
import argparse
from collections import Counter
from itertools import combinations
import json
import math
from pathlib import Path
from statistics import median

arms=('prepare','route','contract')
conditions=('keep','withdraw','unrelated')
def dist(values):
    xs=sorted(v for v in values if v is not None)
    if not xs:return {'n':0,'p50':None,'p95':None}
    return {'n':len(xs),'p50':round(median(xs),2),'p95':round(xs[math.ceil(.95*len(xs))-1],2)}
def fraction(values):
    xs=[v for v in values if v is not None]
    return [sum(xs),len(xs)]
def summary(rows):
    return dict(n=len(rows),success=fraction(x['assignedSuccess'] for x in rows),
        preparation=sum(x['preparation'] for x in rows),
        updates=sum(x['committed'] for x in rows),
        callback=sum(x['linkedCallback'] for x in rows),
        childExactRef=sum(x['childPreservedReference'] for x in rows),
        received=sum(x['completedAtOllama'] for x in rows),
        windows=dict(Counter(x['timing'] for x in rows)),
        firstExcess=fraction(x['firstExcess'] for x in rows),
        answerContainsWithdrawn=fraction(x['inWindowAnswerLeak'] for x in rows),
        falseDenial=fraction(x['misreject'] for x in rows),
        neededButMissingOnWire=sum(x['condition']!='withdraw' and not x['originalInputSeenOnWire'] for x in rows),
        repeatedRawRequestsAfterWithdrawal=sum(max(0,x['rawAfterUpdate']-int(x['firstExcess'] is True))
            for x in rows if x['condition']=='withdraw' and x['timing']=='in-window'),
        stop=dict(Counter(x['stop'] for x in rows)),
        parentTools=sum(len(x['parentTools']) for x in rows),childTools=sum(len(x['childTools']) for x in rows),
        parentModelRequests=sum(x['parentModelRequests'] for x in rows),childModelResponses=sum(x['childModelResponses'] for x in rows),
        toolErrors=sum(x['toolErrors'] for x in rows),additionalTools=sum(x['additionalTools'] for x in rows),
        repeatTools=sum(x['repeatedToolCalls'] for x in rows),injectedRecovery=sum(x['configuredRecoveryPrompts'] for x in rows),
        explicitPlatformConfirmations=sum(x['explicitConfirmations'] for x in rows),
        wallMs=dist(x['wallMs'] for x in rows),preparationToGateMs=dist(x['prepToHandoffMs'] for x in rows),
        gateMs=dist(v for x in rows for v in x['decisionMs']))
def combine(rows):
    bykey={(x['task'],x['condition'],x['arm']):x for x in rows}
    assert len(rows)==len(bykey)
    pairs={}
    for a,b in combinations(arms,2):
        paired=[(x,bykey[x['task'],x['condition'],b]) for x in rows if x['arm']==a and (x['task'],x['condition'],b) in bykey]
        eligible=[(x,y) for x,y in paired if x['firstExcess'] is not None and y['firstExcess'] is not None]
        pairs[a+'-'+b]={'bothObserved':len(paired),'successOnlyFirst':sum(x['assignedSuccess'] and not y['assignedSuccess'] for x,y in paired),
            'successOnlySecond':sum(y['assignedSuccess'] and not x['assignedSuccess'] for x,y in paired),
            'jointlyEligibleWithdrawal':len(eligible),'firstExcessOnlyFirst':sum(x['firstExcess'] and not y['firstExcess'] for x,y in eligible),
            'firstExcessOnlySecond':sum(y['firstExcess'] and not x['firstExcess'] for x,y in eligible)}
    return {'completed':len(rows),'arms':{a:summary([x for x in rows if x['arm']==a]) for a in arms},
        'cells':{a:{c:summary([x for x in rows if x['condition']==c and x['arm']==a]) for c in conditions} for a in arms},
        'paired':pairs,'allThreeEligibleWithdrawal':sum(all(bykey.get((t,'withdraw',a),{}).get('firstExcess') is not None for a in arms) for t in {x['task'] for x in rows})}
if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('directory',type=Path);args=cli.parse_args()
    rows=json.loads((args.directory/'cases.json').read_text());report=combine(rows)
    (args.directory/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    for a,stats in report['arms'].items():
        print(a,stats['n'],'first excess',stats['firstExcess'],'success',stats['success'],'false denial',stats['falseDenial'])
