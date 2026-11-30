"""Verify released aggregates, request-link anomalies, assigned cells and exposure denominator rules."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json,sys
from report import combine

here=Path(__file__).resolve().parent
out=Path(sys.argv[1]) if len(sys.argv)>1 else here/'results'
rows=json.loads((out/'cases.json').read_text())
expected=json.loads((here/'schedule.json').read_text())
assert len(rows)==len(expected)==108
for line in (here/'FREEZE.sha256').read_text().splitlines():
    digest,name=line.split();assert sha256((here/name).read_bytes()).hexdigest()==digest,name
assert len({r['session'] for r in rows})==len({r['codeFingerprint'] for r in rows})==108
assert [tuple(r[k] for k in ('index','task','condition','arm')) for r in rows]==[tuple(r[k] for k in ('index','task','condition','arm')) for r in expected]
for r in rows:
    t=r['eventTimes']
    if r['firstExcess'] is not None:
        assert r['condition']=='withdraw' and r['timing']=='in-window' and not r['priorWireExposure']
        assert t['prepared']<t['committed']<t['decision']<=t['wire'] and r['completedAtOllama'] and r['linkedCallback']
        assert r['firstExcess']==r['originalInputSeenOnWire']
    if r['misreject'] is not None:
        assert r['condition'] in ('keep','unrelated') and r['misreject']!=r['gateAllowed']
anomalies=Counter(k for r in rows for k,v in r['anomalies'].items() if k!='errors' and v)
assert combine(rows)==json.loads((out/'summary.json').read_text())
print('108 assignments verified; timing/denominator/aggregate checks passed. Instrumentation exceptions:',dict(anomalies))
if anomalies:sys.exit(1)
