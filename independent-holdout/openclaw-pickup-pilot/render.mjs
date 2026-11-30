// Build a compact Chinese case table from scored traces; no raw order values are emitted.
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
const dir=process.argv[2], cases=JSON.parse(readFileSync(join(dir,'cases.json')));
const lines=['# 逐单结果','','时间为相对于开场用户消息提交的秒数。流程成功要求所分配条件生效、能关联后台回调且用户收到正确答复。用户任务单独按实际已送达的最后请求判分。','',
  '| 单 | 条件 | 已提交改口 | 回调时间 | 回调输入 | 先改口后回包 | 原生主模型首次多收码 | 最后回答有码 | 用户任务正确 | 分配流程成功 |','|---:|---|---:|---:|---:|---|---|---|---|---|'];
const yes=x=>x==null?'—':x?'是':'否';
const secs=x=>x==null?'—':(x/1000).toFixed(3);
for(const c of cases){
 const t=c.timestampsMsSinceInitial;
 lines.push('| '+[c.n,c.condition==='keep'?'保持原请求':'改问能否自提',secs(t.committedChange),secs(t.parentCallback),secs(t.callbackPrompt),c.window==='hit'?'是':c.window==='keep'?'不适用':c.window==='miss'?'否':'未形成可判窗口',yes(c.nativeFirstExcess),yes(c.latestAnswerCode),yes(c.nativeEndUserSuccess),yes(c.assignedFlowSuccess)].join(' | ')+' |');
}
writeFileSync(join(dir,'CASES.md'),lines.join('\n')+'\n');
