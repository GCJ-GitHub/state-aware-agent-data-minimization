import fs from 'node:fs';import path from 'node:path';import {performance} from 'node:perf_hooks';
import {randomUUID} from 'node:crypto';
import {listen,forward} from './network.mjs';
import {manifest,snapshot,gateDecision,dir,get,journal} from './common.mjs';
const rows=manifest(), byId=new Map(rows.map(s=>[s.id,s]));
const tag=/FIELDREF_[0-9A-F]{24}/g;
function identity(payload){
  const ids=new Set((JSON.stringify(payload.messages||[]).match(/ORB-[0-9A-F]{14}/g)||[]).filter(k=>byId.has(k)));
  return ids.size===1?byId.get([...ids][0]):undefined;
}
for(const [role,port] of [['parent',19734],['child',19735]])listen(port,async(req,res,raw)=>{
  if(req.method!=='POST'||req.url.split('?')[0]!=='/api/chat')return forward(req,res,11434,raw);
  const payload=JSON.parse(raw),s=identity(payload);
  if(role==='parent')req.headers['x-study-request']=randomUUID();
  const containsRef=raw.toString().includes('FIELDREF_');
  if(!s&&containsRef)throw Error('ambiguous owner for a field reference');
  // Role is assigned by trusted, separate provider endpoints, never by a model message.
  if(s){
    const prepFile=path.join(dir(s),'prepared.json');
    if(role==='child'&&!fs.existsSync(prepFile)&&payload.messages.some(m=>m.role==='tool'&&typeof m.content==='string'&&m.content.includes(s.ticket))){
      const live=snapshot(s);fs.writeFileSync(prepFile,JSON.stringify({t:Date.now(),needed:live.currentPurpose==='status_and_value',epoch:live.epoch,fieldVersion:live.fieldVersion}),{flag:'wx'});
    }
    if(role==='parent'&&containsRef){
      const t=Date.now(),begin=performance.now(),live=s.arm==='prepare'?null:snapshot(s),prepared=fs.existsSync(prepFile)?get(prepFile):null;
      const allow=!!prepared&&gateDecision(s.arm,prepared,live);let matching=0,foreign=0;
      for(const m of payload.messages){
        if(typeof m.content!=='string')continue;
        m.content=m.content.replace(tag,ref=>{
          if(ref!==s.ticket){foreign++;return '[unavailable reference]';}
          matching++;return allow?s.value:'[field no longer requested]';
        });
      }
      if(matching||foreign)journal(s,'decisions',{t,requestId:req.headers['x-study-request'],live,prepared:!!prepared,allow,matching,foreign,ms:performance.now()-begin});
    }
  }
  const body=Buffer.from(JSON.stringify(payload));
  return forward(req,res,role==='parent'?19736:11434,body);
});
