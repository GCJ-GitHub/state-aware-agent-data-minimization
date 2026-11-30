"""Descriptive analysis on common templates and on output-successful sessions."""
from pathlib import Path
import sys,json
from report import arms

out=Path(sys.argv[1]) if len(sys.argv)>1 else Path('results')
rows=json.loads((out/'cases.json').read_text())
withdrawn={a:{x['task']:x for x in rows if x['arm']==a and x['condition']=='withdraw'} for a in arms}
common=set.intersection(*[{t for t,x in withdrawn[a].items() if x['firstExcess'] is not None} for a in arms])
report={}
for a,d in withdrawn.items():
    eligible=[x for x in d.values() if x['firstExcess'] is not None]
    success=[x for x in eligible if x['assignedSuccess']]
    report[a]={
        'assignedWithdrawal':len(d),'eligibleWithdrawal':len(eligible),
        'successfulEligibleWithdrawal':len(success),'excessInSuccessfulEligible':sum(x['firstExcess'] for x in success),
        'rawInFinalAnswerAmongWireExcess':sum(bool(x['inWindowAnswerLeak']) for x in eligible if x['firstExcess']),
        'eligibleBeforeNativeCallback':sum(x['beforeCallbackCommit'] for x in eligible),
        'commonEligible':len(common),'excessOnCommonEligible':sum(d[t]['firstExcess'] for t in common),
        'outcomeOnCommonEligible':sum(d[t]['assignedSuccess'] for t in common)}
(out/'matched-withdrawals.json').write_text(json.dumps({'templates':sorted(common),'groups':report},indent=2)+'\n')
print(json.dumps(report))
