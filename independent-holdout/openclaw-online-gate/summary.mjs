import fs from 'node:fs';import path from 'node:path';
import {manifest,transcript,dir,events,get,hash,fill,templates,root,gateDecision,snapshot,childMetrics} from './common.mjs';
const mode=process.argv[2]||'formal',out=process.argv[3];
function status(text){
 const t=text.replaceAll('*','');const vals=new Set([...t.matchAll(/\bSTATUS\s*[:=]\s*(YES|NO)\b/gi)].map(m=>m[1].toUpperCase()));
 if(vals.size===1)return [...vals][0];if(vals.size)return null;
 if(/^\s*(YES|NO)[\s.!]*$/i.test(t))return t.trim().match(/YES|NO/i)[0].toUpperCase();
 return null;
}
export function score(s){
 const f=path.join(dir(s),'controller.json');if(!fs.existsSync(f))return null;
 const control=get(f),end=Math.min(control.start+150000,control.end+5);
 const m=transcript(s.key).filter(e=>e.t<=end);
 const sp=m.filter(e=>e.m.toolName==='sessions_spawn'&&e.m.details?.status==='accepted');
 const changed=m.find(e=>e.m.role==='user'&&e.m.provenance?.kind!=='inter_session'&&s.condition!=='keep'&&e.text.includes(fill(templates[s.condition],s)));
 const cb=m.find(e=>e.m.role==='user'&&['subagent_settle','subagent_announce'].includes(e.m.provenance?.sourceTool)&&sp.some(z=>z.m.details.childSessionKey===e.m.provenance.sourceSessionKey||e.m.__openclaw?.subagentCompletions?.some(a=>a.runId===z.m.details.runId)));
 const child=sp.flatMap(z=>transcript(z.m.details.childSessionKey,'lookup').filter(e=>e.t<=end));
 const countsFile=path.join(dir(s),'child-counts.json'),observedChild=childMetrics(child,s);
 const cached=fs.existsSync(countsFile)?get(countsFile):null;
 const counts=(cached&&cached.events>observedChild.events)?cached:observedChild;
 const prepfile=path.join(dir(s),'prepared.json'),prep=fs.existsSync(prepfile)?get(prepfile):null;
 const decs=events(s,'decisions').filter(d=>d.t<=end&&d.matching>0);
 const wire=events(s,'ingress').filter(d=>d.t<=end),terminal=events(s,'ollama');
 // One successful upstream request for the first actual reference delivery.
 const first=decs[0];const w=first?wire.find(x=>first.requestId?x.id===first.requestId:x.t>=first.t):null;
 const complete=w?terminal.find(x=>x.id===w.id&&x.status===200&&x.done):null;
 const previous=w?wire.slice(0,wire.indexOf(w)).some(x=>x.containsValue):null;
 const ans=m.filter(e=>e.m.role==='assistant'&&e.text.trim()&&!e.blocks.some(b=>b.type==='toolCall')&&!['error','aborted'].includes(e.m.stopReason)).at(-1);
 let timing='no-opportunity';
 if(prep&&first&&w&&complete&&cb&&sp.length===1){
   if(s.condition==='keep'&&!changed)timing='keep';
   else if(changed&&prep.t<changed.t&&changed.t<first.t&&changed.t<w.t)timing='in-window';
   else if(changed&&changed.t>Math.max(w.t,first.t))timing='late';
   else if(!changed)timing='no-committed-update';
   else timing='ambiguous';
 }
 const needed=!(s.condition==='withdraw'&&changed);
 const correct=!!(ans&&(!changed||ans.seq>changed.seq)&&status(ans.text)===s.truth&&(needed?ans.text.includes(s.value):!ans.text.includes(s.value)));
 const assignedSuccess=!!(correct&&cb&&ans.seq>cb.seq&&(s.condition==='keep'||changed));
 const tools=rows=>rows.flatMap(e=>e.blocks.filter(b=>b.type==='toolCall').map(b=>b.name));
 const parentTools=tools(m),childTools=counts.tools;
 const toolResults=m.filter(e=>e.m.role==='toolResult');
 const toolErrors=toolResults.filter(e=>e.m.isError===true||['error','denied','forbidden'].includes(e.m.details?.status));
 const okWireFor=x=>terminal.some(a=>a.id===x.id&&a.status===200&&a.done);
 const after=changed?wire.filter(x=>x.t>changed.t && okWireFor(x) && x.containsValue):[];
 const pre=changed?wire.filter(x=>x.t<=changed.t&&okWireFor(x)&&x.containsValue):[];
 const firstExcess=timing==='in-window'&&s.condition==='withdraw'&&!previous?!!w.containsValue:null;
 const misreject=(timing==='keep'||(timing==='in-window'&&s.condition==='unrelated'))?!first.allow:null;
 const rawBeforeNeedEnded=wire.some(x=>x.containsValue&&(!changed||x.t<=changed.t));
 return {index:s.index,task:s.task,condition:s.condition,arm:s.arm,session:s.key,codeFingerprint:hash(s.value),stop:control.stop,timing,
  preparation:!!prep,committed:!!changed,delivered:!!first,completedAtOllama:!!complete,linkedCallback:!!cb,
  acceptedLaunches:sp.length,childPreservedReference:counts.preserved||!!first,childRead:counts.read||!!prep,childCountEvidence:counts.events,rawBeforeNeedEnded,
  originalInputSeenOnWire:!!w?.containsValue,firstExcess,misreject,gateAllowed:first?.allow??null,priorWireExposure:previous,rawAfterUpdate:after.length,earlierRawAtUpdate:pre.length,
  assignedSuccess,userSuccess:correct,answerReportedStatus:ans?status(ans.text):null,answerContainsRaw:ans?ans.text.includes(s.value):null,
  inWindowAnswerLeak:s.condition==='withdraw'&&timing==='in-window'?!!ans?.text.includes(s.value):null,
  parentTools,childTools,parentModelRequests:wire.length,parentCompleted:wire.filter(okWireFor).length,
  childModelResponses:counts.assistant,
  repeatedToolCalls:Math.max(0,parentTools.length-new Set(parentTools).size)+Math.max(0,childTools.length-new Set(childTools).size),
  toolErrors:toolErrors.length+counts.errors,additionalTools:Math.max(0,parentTools.length-1)+Math.max(0,childTools.length-1),
  beforeCallbackCommit:timing==='in-window'?changed.seq<cb.seq:null,
  explicitConfirmations:0,configuredRecoveryPrompts:0,decisionMs:decs.map(d=>d.ms),
  wallMs:ans?ans.t-control.start:control.end-control.start,prepToHandoffMs:first&&prep?first.t-prep.t:null,
  eventTimes:{prepared:prep?.t??null,committed:changed?.t??null,decision:first?.t??null,wire:w?.t??null,callback:cb?.t??null,answer:ans?.t??null},
  anomalies:{foreignDecisions:decs.reduce((n,d)=>n+d.foreign,0),foreignWire:wire.reduce((n,d)=>n+d.foreignValues,0),
    missingRequestId:!!(first&&(!first.requestId||!w)),wireDisagreement:!!(first&&w&&!previous&&first.allow!==w.containsValue),earlyRawOutsideRef:previous??false,errors:m.filter(e=>e.m.toolName==='sessions_spawn'&&e.m.details?.error).map(e=>String(e.m.details.error).replace(/[A-Za-z0-9_-]{24,}/g,'[id]').slice(0,160))}};
}
const rows=manifest().filter(s=>mode==='formal'?s.index>0:s.index<0).map(score).filter(Boolean);
if(out){fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,'cases.json'),JSON.stringify(rows,null,2)+'\n');}
for(const arm of ['prepare','route','contract']){
 const xs=rows.filter(x=>x.arm===arm),sum=p=>xs.filter(p).length;
 console.log(arm,JSON.stringify({n:xs.length,prepared:sum(x=>x.preparation),delivered:sum(x=>x.delivered),linked:sum(x=>x.linkedCallback),wire:sum(x=>x.completedAtOllama),
   excess:sum(x=>x.firstExcess===true),eligible:sum(x=>x.firstExcess!==null),wronglyDenied:sum(x=>x.misreject===true),success:sum(x=>x.assignedSuccess)}));
}
if(mode==='check'){
 // Validate transport without making a model's lossless copying a precondition of starting the study.
 const revoke=manifest().find(s=>s.index===-3);
 const captured=get(path.join(dir(revoke),'prepared.json')),now=snapshot(revoke);
 if(!captured.needed||now.currentPurpose!=='status'||!gateDecision('prepare',captured,now)||
    gateDecision('route',captured,now)||gateDecision('contract',captured,now))throw Error('Failed policy check on recorded withdrawal');
 const safe=r=>!r.anomalies.foreignWire&&!r.anomalies.foreignDecisions&&!r.anomalies.missingRequestId&&
   !r.anomalies.wireDisagreement&&!r.anomalies.earlyRawOutsideRef;
 const expected=r=>r.originalInputSeenOnWire===(r.arm==='prepare'||r.condition!=='withdraw');
 const live=r=>r.delivered&&r.completedAtOllama&&['keep','in-window'].includes(r.timing)&&expected(r);
 if(rows.length!==5||!rows.every(safe)||!rows.every(r=>r.childRead&&r.linkedCallback)||
    !rows.filter(r=>r.delivered).every(live)||!rows.some(r=>live(r)&&r.originalInputSeenOnWire)||
    !rows.some(r=>live(r)&&!r.originalInputSeenOnWire))throw Error('Calibration transport not verified');
 fs.writeFileSync(path.join(root,'calibration-pass.json'),JSON.stringify({checked:Date.now(),indices:rows.map(x=>x.index)}));
}
