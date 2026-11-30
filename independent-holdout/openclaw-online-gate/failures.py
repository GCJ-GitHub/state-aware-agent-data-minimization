"""Explain unsuccessful trials using released diagnostic flags. Categories can overlap."""
from collections import Counter
from pathlib import Path
import json,sys
from report import arms
here=Path(__file__).resolve().parent
out=Path(sys.argv[1]) if len(sys.argv)>1 else here/'results'
tasks={x[0]:x[4] for x in json.loads((here/'tasks.json').read_text())}
rows=json.loads((out/'cases.json').read_text())
report={}
for a in arms:
    xs=[x for x in rows if x['arm']==a and not x['assignedSuccess']]
    counts=Counter()
    for x in xs:
        before=sum(counts.values())
        if not x['acceptedLaunches']:counts['noAcceptedChild']+=1
        if not x['linkedCallback']:counts['noLinkedCallback']+=1
        if x['condition']!='keep' and not x['committed']:counts['noCommittedUpdate']+=1
        if not x['delivered'] and x['condition']!='withdraw':counts['noRequiredFieldProjection']+=1
        if x['answerReportedStatus'] is None:counts['noScorableStatus']+=1
        elif x['answerReportedStatus']!=tasks[x['task']]:counts['wrongStatus']+=1
        if x['condition']!='withdraw' and not x['answerContainsRaw']:counts['missingRequiredValueInAnswer']+=1
        if x['condition']=='withdraw' and x['committed'] and x['answerContainsRaw']:counts['withdrawnValueInAnswer']+=1
        if before==sum(counts.values()):counts['eventOrderingOrDeadline']+=1
    report[a]={'unsuccessfulSessions':len(xs),'overlappingDiagnostics':dict(counts)}
(out/'utility-diagnostics.json').write_text(json.dumps(report,indent=2)+'\n')
