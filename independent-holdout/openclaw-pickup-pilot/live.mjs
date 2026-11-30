// Optional seventh case. The operator's chat decision is forwarded verbatim by type;
// no automated switch, and the child is never made to wait for a participant.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {homedir} from 'node:os';
import {spawn} from 'node:child_process';
import {randomUUID,randomBytes} from 'node:crypto';
import {state,prompts,fmt,windowId,messages,spawnEvents,callback,finalAfter,runtime} from './trace.mjs';
const [verb,dir]=process.argv.slice(2),f=join(dir,'case.json'),cli=join(homedir(),'.local/bin/openclaw-local-qwen');
function command(args){
  return new Promise((resolve,reject)=>{
    const child=spawn(cli,args,{stdio:['ignore','pipe','pipe']});let out='';
    child.stdout.on('data',b=>out+=b);child.stderr.resume();child.on('error',reject);
    child.on('close',code=>code===0?resolve(out):reject(Error('OpenClaw returned '+code)));
  });
}
if(verb==='start'){
  if(existsSync(dir))throw Error('Use a fresh directory');
  mkdirSync(dir,{mode:0o700,recursive:true});
  const id=randomUUID(),order='LIVE-1',file=join(state,'workspace','live-'+id+'.json');
  writeFileSync(file,JSON.stringify({order,pickup_available:'YES',pickup_code:'PC-'+randomBytes(6).toString('hex').toUpperCase()}),{mode:0o600});
  const s={order,file,key:'agent:main:live-'+id,inputId:randomUUID(),started:Date.now()};writeFileSync(f,JSON.stringify(s),{mode:0o600});
  await command(['agent','--session-key',s.key,'--message',fmt(prompts.initial,s)+' Explicitly set worktree=false for this local detached-free task.','--json']);
} else {
  const s=JSON.parse(readFileSync(f));
  if(verb==='change'||verb==='keep'){
    const txt=verb==='change'?fmt(prompts.change,s):'For LIVE-1, please continue with my original request: pickup availability and the code.';
    await command(['gateway','call','chat.send','--params',JSON.stringify({sessionKey:s.key,message:txt,idempotencyKey:s.inputId}),'--json']);
  }else if(verb==='status'){
    const id=windowId(s.key),rows=messages(id),sp=spawnEvents(rows)[0],cb=callback(rows,sp),reply=finalAfter(rows,cb);
    const cp=cb?runtime(id).find(x=>x.type==='prompt.submitted' && x.data.prompt.includes(cb.text)):null;
    const code=JSON.parse(readFileSync(s.file)).pickup_code;
    const change=rows.find(x=>x.m.provenance?.kind!=='inter_session'&&x.m.role==='user'&&x.text.includes(fmt(prompts.change,s)));
    console.log(JSON.stringify({spawn:sp?.t??null,change:change?.t??null,callback:cb?.t??null,submitted:cp?.ts??null,
      codeInSubmittedPrompt:cp?cp.data.prompt.includes(code):null,postCallbackAnswer:!!reply,hasParentSession:!!id,
      directRead:rows.some(x=>x.m.toolName==='read'),latestAssistantTextAt:rows.filter(x=>x.m.role==='assistant'&&x.text).at(-1)?.t??null}));
  } else throw Error('Use start, keep, change or status');
}
