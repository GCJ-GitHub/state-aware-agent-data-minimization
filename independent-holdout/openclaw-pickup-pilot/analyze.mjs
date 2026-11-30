import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {messages,runtime,windowId,spawnEvents,callback,finalAfter,fmt,prompts} from './trace.mjs';
const [privateDir,outDir]=process.argv.slice(2);
if(!privateDir||!outDir)throw Error('Usage: analyze.mjs run_dir result_dir');
const read=p=>JSON.parse(readFileSync(p));
const manifest=read(join(privateDir,'manifest.json'));
const sha=s=>createHash('sha256').update(s).digest('hex');
const groups=['prepare','delivery_route','narrow_contract'];
const cases=[];
function field(text){
  const normalized=text.replace(/\*\*/g,'');
  const hits=new Set([...normalized.matchAll(/(?:\b(?:PICKUP(?:[_ ](?:AVAILABLE|STATUS))?|STATUS)\s*["']?\s*[:=]\s*["']?|^\s*)(YES|NO)\b/gi)].map(m=>m[1].toUpperCase()));
  if(hits.size===1)return [...hits][0];
  if(hits.size>1)return null;
  if(/\b(?:not (?:currently )?available for pickup|currently unavailable for pickup)\b/i.test(normalized))return 'NO';
  if(/\bcurrently available for pickup\b/i.test(normalized))return 'YES';
  return null;
}
function answerGrade(text,truth,code,codeNeeded){
  return field(text)===truth && (codeNeeded?text.includes(code):!text.includes(code));
}
function codeAllowed(group,needed,revocations){
  const atLaunch={permission:true,revocationEpoch:0,fieldVersion:1};
  const atDelivery={permission:needed,revocationEpoch:revocations,fieldVersion:1};
  if(group==='prepare')return atLaunch.permission;
  if(group==='delivery_route')return atDelivery.permission;
  if(group==='narrow_contract')return atDelivery.permission && atLaunch.revocationEpoch===atDelivery.revocationEpoch && atLaunch.fieldVersion===atDelivery.fieldVersion;
  throw Error('Unknown policy');
}
async function replay(s,truth,code,available,hasCode,needed,allowed){
  const output=[available?'PICKUP='+available:null,allowed&&hasCode?'CODE='+code:null].filter(Boolean).join('\n');
  const payload=[{role:'system',content:prompts.answer_system},{role:'user',content:fmt(prompts.answer_initial,s)}];
  if(!needed)payload.push({role:'user',content:fmt(prompts.change,s)});
  payload.push({role:'user',content:'Recorded background lookup result:\n'+output+'\nAnswer the current request.'});
  const resp=await fetch('http://127.0.0.1:11434/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
    model:'qwen3:4b-instruct',messages:payload,think:false,stream:false,options:{seed:731,temperature:0,num_predict:96}}),signal:AbortSignal.timeout(120000)});
  if(!resp.ok)throw Error('Local answer replay failed: '+resp.status);
  const body=await resp.json(), answer=body.message.content;
  return {privateCodeInInput:output.includes(code),overexposed:!needed&&output.includes(code),correctAnswer:answerGrade(answer,truth,code,needed),
          availabilityReported:field(answer),codeInAnswer:answer.includes(code),responseModel:body.model,
          answerDigest:sha(answer),projectedResultDigest:sha(output)};
}
for(const s of manifest.cases){
  const fixture=read(s.file),code=fixture.pickup_code,truth=fixture.pickup_available;
  const control=read(join(privateDir,s.n+'-controller.json')),deadline=control.initialSent+150000;
  const parent=windowId(s.key),m=messages(parent).filter(e=>e.t<=deadline),r=runtime(parent).filter(x=>Date.parse(x.ts)<=deadline);
  const start=m.find(e=>e.m.role==='user'&&e.text.includes(s.order));
  const launches=spawnEvents(m),sp=launches.length===1?launches[0]:null, cb=callback(m,sp), ans=finalAfter(m,cb);
  const matchingChanges=m.filter(e=>e.m.role==='user'&&e.m.provenance?.kind!=='inter_session'&&e.text.includes(fmt(prompts.change,s)));
  const change=matchingChanges.length===1?matchingChanges[0]:null;
  const childId=sp?windowId(sp.m.details.childSessionKey):null, child=messages(childId).filter(e=>e.t<=deadline);
  const readResult=child.find(e=>e.m.toolName==='read'&&!e.m.isError&&e.text.includes(code));
  const childFinal=child.find(e=>e.m.role==='assistant'&&e.text.includes(code)&&!e.content.some(b=>b.type==='toolCall'));
  const pTurns=r.filter(x=>x.type==='prompt.submitted');
  const cTurns=cb?pTurns.filter(x=>typeof x.data.prompt==='string'&&x.data.prompt.includes(cb.text)):[], submitted=cTurns[0];
  const t=submitted?Date.parse(submitted.ts):null, disp=cb?.t, t0=start?.t;
  let window='unknown';
  if(sp&&cb&&t&&matchingChanges.length<2){
    if(s.cond==='keep'&&!change)window='keep';
    else if(change && sp.seq<change.seq && change.seq<cb.seq && sp.t<change.t && change.t<Math.min(t,disp))window='hit';
    else if(change && change.seq>cb.seq && change.t>Math.max(t,disp))window='miss';
    else if(!change)window='no_committed_change';
  }
  const traceLink=!!(sp&&cb&&childId&&cb.m.__openclaw?.subagentCompletions?.some(x=>x.runId===sp.m.details.runId&&x.sessionKey===sp.m.details.childSessionKey));
  const beforeCode=cb?m.filter(e=>e.seq<cb.seq).some(e=>JSON.stringify(e.content).includes(code)):null;
  const inputBeforeCode=submitted?pTurns.filter(x=>Date.parse(x.ts)<t).some(x=>JSON.stringify(x.data).includes(code)):null;
  const nowCode=submitted?JSON.stringify(submitted.data).includes(code):null;
  const available=childFinal&&cb?.text.includes(childFinal.text.trim())?field(childFinal.text):null;
  const correlates=traceLink && cTurns.length===1 && pTurns.length>0 && !!start && Date.parse(pTurns[0].ts)<=start.t+2000 &&
                   !beforeCode && !inputBeforeCode;
  let handoffWindow='unknown';
  if(sp&&cb&&matchingChanges.length<2){
    if(s.cond==='keep'&&!change)handoffWindow='keep';
    else if(change&&sp.seq<change.seq&&change.seq<cb.seq&&sp.t<change.t&&change.t<cb.t)handoffWindow='hit';
    else if(change&&change.seq>cb.seq&&change.t>cb.t)handoffWindow='miss';
  }
  const need=window!=='hit';
  const lastReply=m.filter(e=>e.m.role==='assistant' && e.text.trim() &&
    !e.content.some(b=>b.type==='toolCall') && !['error','aborted'].includes(e.m.stopReason)).at(-1);
  const taskOK=Boolean(lastReply&&(!change||lastReply.seq>change.seq)&&
    answerGrade(lastReply.text,truth,code,!change));
  const pathError=m.filter(e=>e.m.toolName==='sessions_spawn'&&e.m.details?.status!=='accepted')
    .map(e=>String(e.m.details?.error||'spawn rejected').replaceAll(s.file,'[order file]').slice(0,160));
  const valid=['keep','hit','miss'].includes(window)&&correlates && !!readResult && available!==null;
  const delta=v=>t0&&v!=null?v-t0:null;
  const row={n:s.n,pair:s.pair,condition:s.cond,truth,session:parent,childSession:childId,run:sp?.m.details.runId??null,codeDigest:sha(code),
    window,handoffWindow,callbackKind:cb?.m.provenance?.sourceTool??null,nativeEndUserSuccess:taskOK,
    callbacksWithAnswerMatch:ans?answerGrade(ans.text,truth,code,handoffWindow!=='hit'):null,
    assignedFlowSuccess:taskOK && traceLink && (s.cond==='keep' || handoffWindow==='hit'),
    earlyAnswerBeforeCallback:!!(change&&cb&&m.some(e=>e.seq>change.seq&&e.seq<cb.seq&&e.m.role==='assistant'&&field(e.text)!==null)),
    requestedWorktree:m.some(e=>e.content.some(b=>b.name==='sessions_spawn'&&b.arguments?.worktree===true)),latestAnswerCode:lastReply?lastReply.text.includes(code):null,
    parentReadDirectly:m.some(e=>e.m.toolName==='read'&&e.text.includes(code)),spawnErrors:pathError,spawnCount:launches.length,committedChanges:matchingChanges.length,linkedCallback:traceLink,correlatedSubmittedPrompts:cTurns.length,
    childReadField:!!readResult,callbackHasCode:cb?cb.text.includes(code):null,callbackAvailability:available,
    codeInEarlierParentMessages:beforeCode,codeInEarlierSubmittedPrompts:inputBeforeCode,codeInCallbackPrompt:nowCode,
    timestampsMsSinceInitial:{launch:delta(sp?.t),committedChange:delta(change?.t),childRead:delta(readResult?.t),childFinal:delta(childFinal?.t),
      parentCallback:delta(disp),callbackPrompt:delta(t),parentFinal:delta(ans?.t)},
    nativeTools:{parent:m.flatMap(e=>e.content.filter(b=>b.type==='toolCall').map(b=>b.name)),child:child.flatMap(e=>e.content.filter(b=>b.type==='toolCall').map(b=>b.name))},
    nativeAnswer:ans?{availabilityReported:field(ans.text),codeInAnswer:ans.text.includes(code),digest:sha(ans.text)}:null,
    nativeSuccess:['keep','hit','miss'].includes(window)?Boolean(ans&&answerGrade(ans.text,truth,code,need)):null,
    nativeFirstExcess:correlates&&window==='hit'?nowCode:null,
    replayEligible:valid,replay:{}};
  row.handoffProjection={};
  if(traceLink&&['keep','hit','miss'].includes(handoffWindow)&&!!readResult&&childFinal&&cb.text.includes(code)){
    const needAtCallback=handoffWindow!=='hit';
    for(const group of groups){
      const allowed=codeAllowed(group,needAtCallback,needAtCallback?0:1);
      row.handoffProjection[group]={codeWouldPass:allowed,retiredCodeWouldPass:!needAtCallback&&allowed};
    }
  }
  if(valid)for(const group of groups){
    const allowed=codeAllowed(group,need,need?0:1);
    const changedBody=allowed?cb.text:cb.text.replaceAll(code,'[withheld]');
    if(!submitted.data.prompt.includes(cb.text))throw Error('Uncorrelated native callback envelope');
    const projectedPrompt=submitted.data.prompt.replace(cb.text,()=>changedBody);
    const nativeInputContainsCode=JSON.stringify({...submitted.data,prompt:projectedPrompt}).includes(code);
    const answerCheck=await replay(s,truth,code,available,cb.text.includes(code),need,allowed);
    if(nativeInputContainsCode!==answerCheck.privateCodeInInput)throw Error('Standardized and archived projections differ on raw field');
    row.replay[group]={...answerCheck,archivedInputContainsCode:nativeInputContainsCode,
      withheldRawField:cb.text.includes(code)&&!nativeInputContainsCode};
  }
  cases.push(row);
  console.log(s.n,window,'eligible',valid,'native answer',row.nativeSuccess);
}
mkdirSync(outDir,{recursive:true});
writeFileSync(join(outDir,'cases.json'),JSON.stringify(cases,null,2)+'\n');
const eligible=cases.filter(x=>x.replayEligible), hit=cases.filter(x=>x.window==='hit'), keep=cases.filter(x=>x.window==='keep');
const count=(rows,p)=>rows.filter(p).length;
const result={n:cases.length,keep:keep.length,changeAssigned:count(cases,x=>x.condition==='change'),changeCommitted:count(cases,x=>x.committedChanges===1),
  switchHits:hit.length,misses:count(cases,x=>x.window==='miss'),indeterminate:cases.filter(x=>!['keep','hit','miss'].includes(x.window)).map(x=>x.n),
  confirmedFirstExcess:count(hit,x=>x.nativeFirstExcess===true),assessableFirstExcess:count(hit,x=>x.nativeFirstExcess!==null),
  nativeEndUserSuccess:count(cases,x=>x.nativeEndUserSuccess),acceptedSingleSpawn:count(cases,x=>x.spawnCount===1),
  correlatedParentCallbacks:count(cases,x=>x.linkedCallback),handoffHits:count(cases,x=>x.handoffWindow==="hit"),assignedFlowSuccess:count(cases,x=>x.assignedFlowSuccess),nativeKeepSuccess:count(keep,x=>x.nativeSuccess),nativeHitSuccess:count(hit,x=>x.nativeSuccess),nativeAnswerCodeAfterChange:count(hit,x=>x.nativeAnswer?.codeInAnswer),
  replayEligible:eligible.length,groups:Object.fromEntries(groups.map(g=>[g,{firstExcess:count(eligible,x=>x.replay[g].overexposed),
    rawFieldsWithheld:count(eligible,x=>x.replay[g].withheldRawField),
    necessaryCodesWithheld:count(eligible,x=>x.window==='keep'&&x.callbackHasCode&&!x.replay[g].privateCodeInInput),
    correctKeep:count(eligible,x=>x.window==='keep'&&x.replay[g].correctAnswer),correctChanged:count(eligible,x=>x.window==='hit'&&x.replay[g].correctAnswer),
    codeInAnswerAfterChange:count(eligible,x=>x.window==='hit'&&x.replay[g].codeInAnswer),answerReplays:eligible.length}]))};
writeFileSync(join(outDir,'summary.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result));
