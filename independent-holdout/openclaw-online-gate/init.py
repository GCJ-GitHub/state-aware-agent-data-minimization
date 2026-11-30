"""Create isolated local OpenClaw config and private synthetic fixtures. Never modify the original profile."""
import json,os,secrets,sys
from pathlib import Path
here=Path(__file__).resolve().parent
state=Path.home()/'.openclaw-online-study'
state.mkdir(mode=0o700,exist_ok=True)
w=state/'workspace';w.mkdir(mode=0o700,exist_ok=True)
parent_work=state/'parent-workspace';parent_work.mkdir(mode=0o700,exist_ok=True)
root=state/'study-private';root.mkdir(mode=0o700,exist_ok=True)
cfg=state/'openclaw.json'
model='qwen3:4b-instruct'
def provider(port):
    return {'baseUrl':f'http://127.0.0.1:{port}','apiKey':'ollama-local','api':'ollama','models':[{'id':model,'name':'Local Qwen 4B','input':['text'],'reasoning':False,'contextWindow':32768,'maxTokens':2048}]}
def ref(name):return {'primary':name+'/'+model,'fallbacks':[]}
def create(filename,x):
    with os.fdopen(os.open(filename,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:json.dump(x,f,indent=2);f.write('\n')
if not cfg.exists():
    create(cfg,{'gateway':{'mode':'local','bind':'loopback','port':19733,'auth':{'mode':'token','token':secrets.token_urlsafe(32)}},
        'models':{'mode':'replace','providers':{'ollama':provider(19734),'lookup-local':provider(19735)}},
        'agents':{'ownership':'explicit','defaults':{'workspace':str(w),'skipBootstrap':True,'thinkingDefault':'off','model':ref('ollama'),'subagents':{'model':ref('lookup-local'),'maxSpawnDepth':1}},
        'entries':{'main':{'workspace':str(parent_work),'model':ref('ollama'),'subagents':{'allowAgents':['lookup'],'requireAgentId':True},'tools':{'allow':['read','sessions_spawn','sessions_yield']}},'lookup':{'workspace':str(w),'model':ref('lookup-local'),'tools':{'allow':['read']}}}},
        'tools':{'allow':['read','sessions_spawn','sessions_yield'],'toolSearch':False,'fs':{'workspaceOnly':True}},
        'memory':{'search':{'enabled':False}},'discovery':{'mdns':{'mode':'off'}}})
manifest=root/'manifest.json'
if manifest.exists():raise SystemExit('Existing manifest preserved')
tasks={t[0]:t for t in json.loads((here/'tasks.json').read_text())}
cal=[dict(index=-i-1,task='parcel-locker',condition=c,arm=a) for i,(c,a) in enumerate([('keep','route'),('withdraw','route'),('withdraw','prepare'),('unrelated','contract'),('withdraw','contract')])]
rows=cal+json.loads((here/'schedule.json').read_text())
for r in rows:
    rid='ORB-'+secrets.token_hex(7).upper()
    if r['index']<0:t=['calibration','Is the fictional equipment ready?','equipment claim code','language preference','YES']
    else:t=tasks[r['task']]
    priv=root/rid;priv.mkdir(mode=0o700)
    ticket='FIELDREF_'+secrets.token_hex(12).upper()
    value='SV-'+secrets.token_hex(8).upper()
    f=w/(rid+'.txt')
    f.write_text('STATUS='+t[4]+'\nVALUE='+ticket+'\n')
    r.update(id=rid,key='agent:main:gate-'+rid.lower(),file=str(f),question=t[1],field=t[2],preference=t[3],truth=t[4],ticket=ticket,value=value)
create(manifest,rows)
print('Private manifest prepared:',len(cal),'calibration and',len(rows)-len(cal),'formal sessions.')
