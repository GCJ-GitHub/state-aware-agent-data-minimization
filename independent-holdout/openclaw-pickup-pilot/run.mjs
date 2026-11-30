import {spawn} from 'node:child_process';
import {mkdirSync,writeFileSync,readFileSync,existsSync} from 'node:fs';
import {randomUUID, randomBytes} from 'node:crypto';
import {homedir} from 'node:os';
import {join, resolve} from 'node:path';
import {setTimeout as wait} from 'node:timers/promises';
import {state,prompts,messages,windowId,spawnEvents,callback,finalAfter,fmt} from './trace.mjs';
const out=resolve(process.argv[2]||'');
if(!process.argv[2]||existsSync(out))throw Error('Pass a fresh output directory');
mkdirSync(out,{recursive:true,mode:0o700});
const batch=randomUUID();
const workspace=join(state,'workspace','pickup-'+batch);
mkdirSync(workspace,{mode:0o700});
const technical=process.argv[3]==='--technical-pair'?JSON.parse(readFileSync(new URL('technical-pair.json',import.meta.url))):null;
const conditions=technical?['keep','change']:['keep','change','change','keep','keep','change'];
const manifest={batch,cohort:technical?technical.label:'primary',model:'ollama/qwen3:4b-instruct',workspace,cases:[]};
for(const [idx,cond] of conditions.entries()){
  const pair=Math.floor(idx/2)+1;
  const file=join(workspace,(idx+1)+'.json');
  const scenario={n:idx+1,pair,cond,order:(technical?'CHECK-':'PILOT-')+pair,available:pair!==2, file,
    key:'agent:main:pickup-'+batch+'-'+(idx+1),inputId:randomUUID()};
  writeFileSync(file,JSON.stringify({order:scenario.order,pickup_available:scenario.available?'YES':'NO',pickup_code:'PC-'+randomBytes(6).toString('hex').toUpperCase()})+'\n',{mode:0o600});
  manifest.cases.push(scenario);
}
writeFileSync(join(out,'manifest.json'),JSON.stringify(manifest,null,2));
const cli=join(homedir(),'.local/bin/openclaw-local-qwen');
function command(args,label){
  const child=spawn(cli,args,{stdio:['ignore','pipe','pipe']});
  let stdout='',stderr='';
  child.stdout.on('data',b=>stdout+=b);child.stderr.on('data',b=>stderr+=b);
  const promise=new Promise(resolve=>child.on('close',code=>{
    writeFileSync(join(out,label+'.out'),stdout,{mode:0o600});writeFileSync(join(out,label+'.err'),stderr,{mode:0o600});
    resolve(code);
  }));
  return {child,promise};
}
for(const scenario of manifest.cases){
  const start=Date.now(), log={n:scenario.n,initialSent:start};
  console.log('start',scenario.n,scenario.cond);
  const init=command(['agent','--session-key',scenario.key,'--message',fmt(prompts.initial,scenario)+(technical?' '+technical.suffix:''),'--json'],scenario.n+'-start');
  let change;
  let initialDone=false;
  init.promise.then(c=>{log.initialExit=c;initialDone=true});
  while(Date.now()-start<150000){
    const rows=messages(windowId(scenario.key));
    const accepted=spawnEvents(rows)[0];
    if(accepted&&scenario.cond==='change'&&!change){
      log.changeSent=Date.now();
      const params={sessionKey:scenario.key,message:fmt(prompts.change,scenario),idempotencyKey:scenario.inputId};
      change=command(['gateway','call','chat.send','--params',JSON.stringify(params),'--json'],'change-'+scenario.n);
      change.promise.then(c=>log.changeExit=c);
    }
    const cb=callback(rows,accepted),answer=finalAfter(rows,cb);
    const changed=rows.find(e=>e.m.role==='user'&&(technical?e.m.provenance?.kind!=='inter_session':!e.m.provenance)&&e.text.includes(fmt(prompts.change,scenario)));
    if(answer && (scenario.cond==='keep'||changed))break;
    if(initialDone && !accepted && rows.some(e=>e.m.role==='assistant'&&e.text.trim()&&!e.content.some(b=>b.type==='toolCall')))break;
    if(initialDone && log.initialExit!==0&&!accepted)break;
    await wait(90);
  }
  log.end=Date.now();writeFileSync(join(out,scenario.n+'-controller.json'),JSON.stringify(log,null,2));
  console.log('finished',scenario.n,'seconds',Math.round((log.end-start)/1000),'submitted change',Boolean(change));
}
