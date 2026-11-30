import { DatabaseSync } from 'node:sqlite';
import { brotliDecompressSync, zstdDecompressSync } from 'node:zlib';
import { readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
export const state=join(homedir(),'.openclaw-local-qwen');
export const project=new URL('.',import.meta.url);
export const prompts=JSON.parse(readFileSync(new URL('prompts.json',project)));
export const db=new DatabaseSync(join(state,'agents/main/agent/openclaw-agent.sqlite'),{readOnly:true});
db.exec('pragma busy_timeout=3000');
export function windowId(key) {
  return db.prepare('select session_id from session_windows where session_key=? order by created_at desc limit 1').get(key)?.session_id;
}
export function messages(id) {
  if(!id)return [];
  return db.prepare('select seq,created_at,event_json,event_zstd from transcript_events where session_id=? and message_role is not null order by seq').all(id).map(r=>{
    const raw=JSON.parse(r.event_json||zstdDecompressSync(r.event_zstd).toString());
    const m=raw.message;
    const content=typeof m.content==='string'?[{type:'text',text:m.content}]:m.content||[];
    return {seq:r.seq,t:r.created_at,m,content,text:content.filter(b=>b.type==='text').map(b=>b.text).join('\n')};
  });
}
export function runtime(id) {
  if(!id)return [];
  return db.prepare('select seq,event_json,event_payload,event_codec from trajectory_runtime_events where session_id=? order by seq').all(id).map(r=>{
    if(!r.event_json && r.event_codec!=='br')throw Error('Unexpected runtime codec');
    return JSON.parse(r.event_json||brotliDecompressSync(r.event_payload).toString());
  });
}
export function spawnEvents(rows) {
  return rows.filter(e=>e.m.toolName==='sessions_spawn' && e.m.details?.status==='accepted');
}
export function callback(rows,spawn) {
  if(!spawn)return;
  return rows.find(e=>e.m.role==='user' && ['subagent_settle','subagent_announce'].includes(e.m.provenance?.sourceTool) &&
    (e.m.provenance.sourceSessionKey===spawn.m.details.childSessionKey ||
    JSON.stringify(e.m.__openclaw?.subagentCompletions||[]).includes(spawn.m.details.childSessionKey)));
}
export function finalAfter(rows,cb) {
  if(!cb)return;
  return rows.find(e=>e.seq>cb.seq && e.m.role==='assistant' && e.text.trim() && !e.content.some(b=>b.type==='toolCall') &&
    !['error','aborted'].includes(e.m.stopReason));
}
export function fmt(t,scenario){return t.replaceAll('{order}',scenario.order).replaceAll('{file}',scenario.file);}
