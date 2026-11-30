import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import {messages,runtime,windowId} from './trace.mjs';
const [cache,out]=process.argv.slice(2);
const json=p=>JSON.parse(readFileSync(p));
const frozen=readFileSync(new URL('FREEZE.sha256',import.meta.url),'utf8').trim().split('\n');
for(const line of frozen){const [digest,name]=line.split(/\s+/);assert.equal(createHash('sha256').update(readFileSync(new URL(name,import.meta.url))).digest('hex'),digest);}
const manifest=json(join(cache,'manifest.json'));
const runs=manifest.cases, rows=json(join(out,'cases.json')),report=json(join(out,'summary.json'));
const arms=manifest.cohort==='post-pilot-worktree-control'?['keep','change']:['keep','change','change','keep','keep','change'];
assert.equal(rows.length,arms.length);assert.equal(new Set(runs.map(s=>s.key)).size,arms.length);
assert.deepEqual(runs.map(x=>x.cond),arms);
const seen=new Set();
for(const [i,s] of runs.entries()){
  const x=rows[i], field=json(s.file).pickup_code;
  assert(!seen.has(field));seen.add(field);
  assert(!JSON.stringify(x).includes(field));
  const parent=messages(windowId(s.key));
  if(!x.replayEligible)continue;
  const cb=parent.find(e=>['subagent_settle','subagent_announce'].includes(e.m.provenance?.sourceTool)&&e.m.__openclaw?.subagentCompletions?.some(c=>c.runId===x.run));
  assert(cb);
  const before=parent.slice(0,parent.indexOf(cb));
  assert(before.every(e=>!JSON.stringify(e.content).includes(field)));
  const prompt=runtime(x.session).find(e=>e.type==='prompt.submitted'&&e.data.prompt.includes(cb.text));
  assert(prompt);
  assert.equal(JSON.stringify(prompt.data).includes(field),x.codeInCallbackPrompt);
  const change=before.find(e=>e.m.role==='user'&&e.m.provenance?.kind!=='inter_session'&&e.text.includes('I no longer need the pickup code.'));
  if(x.window==='hit'){
    assert(change&&change.t<Math.min(cb.t,Date.parse(prompt.ts)));
    assert(x.replay.prepare.archivedInputContainsCode);
    assert(!x.replay.delivery_route.archivedInputContainsCode);
    assert(!x.replay.narrow_contract.archivedInputContainsCode);
  }
  if(x.window==='keep'){
    assert(!change);
    assert(Object.values(x.replay).every(g=>g.archivedInputContainsCode));
  }
  assert.equal(x.replay.delivery_route.projectedResultDigest,x.replay.narrow_contract.projectedResultDigest);
  assert.equal(x.replay.delivery_route.responseModel,'qwen3:4b-instruct');
}
assert.equal(report.switchHits,rows.filter(s=>s.window==='hit').length);
assert.equal(report.replayEligible,rows.filter(s=>s.replayEligible).length);
console.log('PASS: frozen files, sample, fresh values, parent event linkage, timing, archived prompts and policy projections.');
