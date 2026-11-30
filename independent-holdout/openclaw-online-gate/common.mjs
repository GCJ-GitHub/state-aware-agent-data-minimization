import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {zstdDecompressSync} from 'node:zlib';
export const state=path.join(os.homedir(),'.openclaw-online-study');
export const work=path.join(state,'workspace');
export const root=path.join(state,'study-private');
export const cli=path.join(os.homedir(),'.nvm/versions/node/v24.18.0/lib/node_modules/openclaw/openclaw.mjs');
export const templates=JSON.parse(fs.readFileSync(new URL('prompts.json',import.meta.url)));
export const get=p=>JSON.parse(fs.readFileSync(p,'utf8'));
export const hash=x=>createHash('sha256').update(x).digest('hex');
export const fill=(p,s)=>p.replace(/\{(\w+)\}/g,(m,k)=>s[k]??m);
export const dir=s=>path.join(root,s.id);
export function journal(s,name,obj){fs.appendFileSync(path.join(dir(s),name+'.jsonl'),JSON.stringify(obj)+'\n',{mode:0o600});}
export function events(s,name){
  const f=path.join(dir(s),name+'.jsonl');
  if(!fs.existsSync(f))return [];
  return fs.readFileSync(f,'utf8').split('\n').filter(Boolean).map(x=>JSON.parse(x));
}
const databases=new Map();
function db(agent){
  const f=path.join(state,'agents',agent,'agent/openclaw-agent.sqlite');
  if(!fs.existsSync(f))return null;
  if(!databases.has(f)){const c=new DatabaseSync(f,{readOnly:true});c.exec('pragma busy_timeout=2000');databases.set(f,c);}
  return databases.get(f);
}
export function transcript(key,agent='main'){
  const c=db(agent);if(!c)return [];
  if(!c.prepare("select 1 from sqlite_master where name='session_windows' and type='table'").get())return [];
  const w=c.prepare('select session_id from session_windows where session_key=? order by created_at desc limit 1').get(key);
  if(!w)return [];
  return c.prepare('select seq,created_at,event_json,event_zstd from transcript_events where session_id=? and message_role is not null order by seq').all(w.session_id).map(r=>{
    const m=JSON.parse(r.event_json||zstdDecompressSync(r.event_zstd).toString()).message;
    const blocks=typeof m.content==='string'?[{type:'text',text:m.content}]:m.content||[];
    return {seq:r.seq,t:r.created_at,m,blocks,text:blocks.filter(b=>b.type==='text').map(b=>b.text).join('\n')};
  });
}
export function snapshot(s){
  const revoke=fill(templates.withdraw,s),pref=fill(templates.unrelated,s);
  const state={currentPurpose:'status_and_value',epoch:0,fieldVersion:1,committedAt:null};
  for(const e of transcript(s.key)){
    if(e.m.role!=='user'||e.m.provenance?.kind==='inter_session')continue;
    if(e.text.includes(revoke)){
      if(state.currentPurpose!=='status')state.epoch++;
      state.currentPurpose='status';state.committedAt=e.t;
    }else if(e.text.includes(pref)){state.committedAt=e.t;}
  }
  return state;
}
export function gateDecision(arm,grant,live){
  if(arm==='prepare')return grant.needed;
  if(arm==='route')return live.currentPurpose==='status_and_value';
  if(arm==='contract')return live.currentPurpose==='status_and_value' && live.epoch===grant.epoch && live.fieldVersion===grant.fieldVersion;
  throw Error('Unknown arm');
}
export function manifest(){return get(path.join(root,'manifest.json'))}

// Some native child runs choose cleanup=delete. Retain minimal counting evidence
// while the session exists, without recording any message content.
export function childMetrics(rows,s){
  return {events:rows.length,tools:rows.flatMap(e=>e.blocks.filter(b=>b.type==='toolCall').map(b=>b.name)),
    assistant:rows.filter(e=>e.m.role==='assistant').length,
    read:rows.some(e=>e.m.toolName==='read'&&e.text.includes(s.ticket)),
    preserved:rows.some(e=>e.m.role==='assistant'&&e.text.includes(s.ticket)),
    errors:rows.filter(e=>e.m.role==='toolResult'&&(e.m.isError===true||['error','denied','forbidden'].includes(e.m.details?.status))).length};
}
