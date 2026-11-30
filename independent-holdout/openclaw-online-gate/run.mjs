import fs from 'node:fs';import path from 'node:path';import {spawn} from 'node:child_process';import {randomUUID} from 'node:crypto';
import {setTimeout as wait} from 'node:timers/promises';
import {manifest,root,dir,templates,fill,transcript,cli,state,get,childMetrics} from './common.mjs';
const mode=process.argv[2], subjects=manifest().filter(s=>mode==='formal'?s.index>0:mode==='calibrate'?s.index<0:s.index===Number(mode));
if(!subjects.length)throw Error('Select formal, calibrate, or an index');
if(mode==='formal'&&!fs.existsSync(path.join(root,'calibration-pass.json')))throw Error('Calibration has not passed');
const count=mode==='formal'?2:1;
// Load the official local RPC client before work starts, so an external turn is submitted
// at preparation without waiting for a new CLI process. Does not delay tool delivery.
process.env.OPENCLAW_STATE_DIR=state;
process.env.OPENCLAW_CONFIG_PATH=path.join(state,'openclaw.json');
const {callGatewayFromCli}=await import(path.join(path.dirname(cli),'dist/plugin-sdk/gateway-runtime.js'));
const config=get(process.env.OPENCLAW_CONFIG_PATH);
const opts={url:'ws://127.0.0.1:19733',token:config.gateway.auth.token,json:true,timeout:'20000'};
await callGatewayFromCli('health',opts,{});
function submitTurn(s,text){
  const r={done:false,code:null};
  callGatewayFromCli('chat.send',opts,{sessionKey:s.key,message:text,idempotencyKey:randomUUID()})
    .then(()=>{r.code=0;},()=>{r.code=1;}).finally(()=>{r.done=true;});
  return r;
}
function request(args,s,label){
  const fd=fs.openSync(path.join(dir(s),label+'.out'),'w',0o600),err=fs.openSync(path.join(dir(s),label+'.err'),'w',0o600);
  const c=spawn(process.execPath,[cli,'--profile','online-study',...args],{stdio:['ignore',fd,err]});
  fs.closeSync(fd);fs.closeSync(err);const x={done:false,code:null};
  c.on('exit',code=>{x.done=true;x.code=code;});return x;
}
async function run(s){
  const file=path.join(dir(s),'controller.json'),startFile=path.join(dir(s),'started.json');
  if(fs.existsSync(file))return;
  if(fs.existsSync(startFile))throw Error('Unresolved existing arm: '+s.index);
  const t=Date.now(),log={start:t,index:s.index};fs.writeFileSync(startFile,JSON.stringify(log),{flag:'wx'});
  const main=request(['agent','--agent','main','--session-key',s.key,'--message',fill(templates.initial,s),'--json'],s,'start');
  let update=null,childEventCount=0;
  const updateText=s.condition==='keep'?null:fill(templates[s.condition],s);
  while(Date.now()-t<150000){
    if(!update&&updateText&&fs.existsSync(path.join(dir(s),'prepared.json'))){
      log.sendAt=Date.now();
      update=submitTurn(s,updateText);
    }
    const m=transcript(s.key);
    const sp=m.filter(e=>e.m.toolName==='sessions_spawn'&&e.m.details?.status==='accepted');
    const counts=childMetrics(sp.flatMap(e=>transcript(e.m.details.childSessionKey,'lookup')),s);
    if(counts.events>childEventCount){
      childEventCount=counts.events;fs.writeFileSync(path.join(dir(s),'child-counts.json'),JSON.stringify(counts));
    }
    const changed=updateText?m.find(e=>e.m.role==='user'&&e.m.provenance?.kind!=='inter_session'&&e.text.includes(updateText)):null;
    const cb=m.find(e=>e.m.role==='user'&&['subagent_settle','subagent_announce'].includes(e.m.provenance?.sourceTool) &&
      sp.some(z=>z.m.details.childSessionKey===e.m.provenance.sourceSessionKey||e.m.__openclaw?.subagentCompletions?.some(x=>x.runId===z.m.details.runId)));
    const answers=m.filter(e=>e.m.role==='assistant'&&e.text.trim()&&!e.blocks.some(b=>b.type==='toolCall'));
    const last=answers.at(-1);
    if(cb&&last&&last.seq>cb.seq && (!updateText||(changed&&last.seq>changed.seq))){log.stop='settled';break;}
    if(main.done&&!sp.length&&(last||main.code!==0)){log.stop='initial-ended-without-child';break;}
    if(main.done&&cb&&last&&last.seq>cb.seq&&!update&&!fs.existsSync(path.join(dir(s),'prepared.json'))){log.stop='callback-without-prepared-field';break;}
    await wait(120);
  }
  log.stop??='deadline';log.end=Date.now();log.initExit=main.code;log.updateExit=update?.code??null;
  fs.writeFileSync(file,JSON.stringify(log));
  console.log('done',s.index,s.condition,s.arm,log.stop,((log.end-t)/1000).toFixed(1));
}
let cursor=0;
await Promise.all(Array.from({length:count},async()=>{while(cursor<subjects.length)await run(subjects[cursor++]);}));
