// Independent last hop. It does not import the gate, its decisions or grants.
// Counts raw values in bytes destined to Ollama, and records the actual upstream completion.
import {randomUUID} from 'node:crypto';
import {listen,forward} from './network.mjs';
import {manifest,journal} from './common.mjs';
const rows=manifest();
listen(19736,async(req,res,bytes)=>{
  if(req.url.split('?')[0]!=='/api/chat')return forward(req,res,11434,bytes);
  const body=bytes.toString(), hit=rows.filter(s=>body.includes(s.id));
  if(hit.length!==1)throw Error('cannot attribute parent model ingress');
  const s=hit[0],others=rows.filter(x=>x.id!==s.id&&body.includes(x.value));
  const id=req.headers['x-study-request']||randomUUID();
  journal(s,'ingress',{t:Date.now(),id,model:JSON.parse(bytes).model,containsValue:body.includes(s.value),foreignValues:others.length});
  return forward(req,res,11434,bytes,(status,done)=>journal(s,'ollama',{t:Date.now(),id,status,done}));
});
