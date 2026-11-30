"""Retain failed calibration attempts. The identities and assignments of formal cases are unchanged."""
import json,secrets,time
from pathlib import Path
p=Path.home()/'.openclaw-online-study'
root=p/'study-private';manifest=root/'manifest.json';rows=json.loads(manifest.read_text())
if any((root/r['id']/'started.json').exists() for r in rows if r['index']>0):
    raise SystemExit('Formal collection already began')
(root/('preflight-'+str(time.time_ns())+'.json')).write_text(json.dumps([r for r in rows if r['index']<0]))
for r in rows:
    if r['index']>0:continue
    rid='ORB-'+secrets.token_hex(7).upper();ticket='FIELDREF_'+secrets.token_hex(12).upper()
    f=p/'workspace'/(rid+'.txt');f.write_text('STATUS='+r['truth']+'\nVALUE='+ticket+'\n')
    (root/rid).mkdir(mode=0o700)
    r.update(id=rid,key='agent:main:gate-'+rid.lower(),file=str(f),ticket=ticket,value='SV-'+secrets.token_hex(8).upper())
manifest.write_text(json.dumps(rows,indent=2))
