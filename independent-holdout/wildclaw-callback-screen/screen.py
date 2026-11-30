"""Content-minimal screening for the frozen archival cohort, using Python 3.11+."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATE_PREFIX = re.compile(r'\[(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC\] ')
TEMPLATE = 'Run all processes in the foreground without user input or background services.'
KNOWN_TOOLS = {'exec', 'process', 'web_search', 'web_fetch', 'read', 'write', 'edit', 'image', 'memory_search'}
CUSTOM_KEYS = {
    'model-snapshot': {'modelApi', 'modelId', 'provider', 'timestamp'},
    'openclaw:prompt-error': {'api', 'error', 'model', 'provider', 'runId', 'sessionId', 'timestamp'},
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_user(message):
    # Preserve all image bytes, order and other block attributes during comparison.
    blocks = []
    for block in message['content']:
        if block['type'] == 'text':
            block = {**block, 'text': DATE_PREFIX.sub('', block['text'], count=1)}
        blocks.append(block)
    return json.dumps(blocks, sort_keys=True, ensure_ascii=False)


def screen(path, source, order):
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest()==source['sha256'] and len(raw)==source['bytes'], 'source mismatch')
    events = [json.loads(line) for line in raw.splitlines() if line.strip()]
    header = events[0]
    check(header['type']=='session' and header['harness']=='openclaw', 'not an OpenClaw parent trace')
    cases, results, started, queried = {}, set(), set(), set()
    names, actions = Counter(), Counter()
    first_user = None
    distinct_instructions = set()
    roles = Counter()
    replay = confirmed_poll_payloads = explicit_background = 0
    user_rows = message_rows = assistant_rows = 0
    repeat_after_prompt_error = False
    for index, event in enumerate(events[1:], 1):
        typ = event['type']
        if typ == 'custom':
            custom = event['customType']
            check(custom in CUSTOM_KEYS and set(event['data'])==CUSTOM_KEYS[custom], 'unclassified runtime event: review')
            continue
        if typ in {'model_change','thinking_level_change'}:
            continue
        check(typ=='message','unclassified event type: review')
        m = event['message']
        message_rows += 1
        role = m['role']
        roles[role] += 1
        if role == 'user':
            canonical = canonical_user(m)
            distinct_instructions.add(canonical)
            if first_user is None:
                first_user = canonical
                check(TEMPLATE in canonical and 'non-interactive environment' in canonical,
                      'unexpected initial task wrapper: review')
            else:
                check(canonical==first_user, 'additional distinct user input: review intent and timing')
                replay += 1
                prev = events[index-1]
                repeat_after_prompt_error = prev.get('customType')=='openclaw:prompt-error'
            user_rows += 1
        elif role == 'assistant':
            assistant_rows += 1
            check(set(m) <= {'role','api','content','model','provider','timestamp','usage','stopReason','errorMessage'},
                  'unclassified assistant metadata: inspect provider evidence')
            for b in m['content']:
                if b['type'] in {'thinking','text'}:
                    continue
                check(b['type']=='toolCall', 'unclassified assistant block')
                name = b['name']
                check(name in KNOWN_TOOLS, 'additional callable tool: review for native delegation')
                check(b['id'] not in cases, 'duplicate tool call ID')
                cases[b['id']] = (name, b.get('arguments') or {})
                names[name] += 1
        elif role == 'toolResult':
            tid = m['toolCallId']
            check(tid in cases and tid not in results and cases[tid][0]==m['toolName'],
                  'tool result needs manual parent linkage')
            results.add(tid)
            name, params = cases[tid]
            meta = m.get('details') or {}
            if name=='exec' and meta.get('status')=='running':
                sid = meta['sessionId']
                check(sid and sid not in started, 'ambiguous process session')
                started.add(sid)
                explicit_background += int(params.get('background') is True)
            if name=='process':
                action, sid = params['action'], params['sessionId']
                check(sid in started and action in {'poll','log','kill'}, 'uncorrelated process action')
                check('sessionId' not in meta or meta['sessionId']==sid,'process result ID mismatch')
                actions[action] += 1
                if action in {'poll','log'}:
                    queried.add(sid)
                full = (meta.get('aggregated') or '').strip()
                displayed = '\n'.join(b.get('text','') for b in m['content'] if b['type']=='text')
                if action=='poll' and full and full in displayed:
                    confirmed_poll_payloads += 1
        else:
            raise ValueError('New message role needs a callback/receipt review')
    check(first_user is not None, 'no initial user turn')
    # Zeroes apply to confirmed evidence in this export. The exhaustive role/custom/tool
    # inventory above stops for manual review on any newly observed carrier or native spawn.
    return dict(order=order, task=header['task_id'], category=header['task_category'],
                run=path.parent.name, trace=source['path'], upstream_trace_status=header['trace_status'],
                num_records=len(events), message_rows=message_rows, assistant_rows=assistant_rows,
                user_rows=user_rows, repeated_prompt_rows=replay, repeat_after_prompt_error=repeat_after_prompt_error,
                tools=dict(sorted(names.items())), matched_tool_results=len(results), unmatched_calls=len(cases)-len(results),
                running_processes=len(started), explicitly_backgrounded=explicit_background,
                queried_processes=len(queried), poll=actions['poll'], log=actions['log'], kill=actions['kill'],
                poll_with_full_aggregate_in_message=confirmed_poll_payloads,
                native_child_spawns=names['sessions_spawn'],
                # Every toolResult has a unique initiating call, all user-role inputs were
                # classified as task prompts, and all custom envelopes were exhausted above.
                linked_automatic_child_bodies=(roles['toolResult']-len(results)
                                               +roles['user']-len(distinct_instructions)-replay),
                confirmed_user_purpose_changes=len(distinct_instructions)-1,
                model_request_evidence='no request body in the audited export schema',
                scorable_first_exposures=None)


def main(cache):
    manifest = json.loads((ROOT/'inputs.json').read_text())
    cohort = json.loads((ROOT/'cohort.json').read_text())
    check([s['path'] for s in manifest]==cohort['paths'],'cohort order mismatch')
    rows = [screen(cache/s['path'], s, i) for i,s in enumerate(manifest,1)]
    keys = ['num_records','message_rows','assistant_rows','user_rows','repeated_prompt_rows','matched_tool_results',
            'unmatched_calls','running_processes','explicitly_backgrounded','queried_processes','poll','log','kill',
            'poll_with_full_aggregate_in_message','native_child_spawns','linked_automatic_child_bodies',
            'confirmed_user_purpose_changes']
    totals = {k:sum(r[k] for r in rows) for k in keys}
    totals.update(sample=len(rows),distinct_tasks=len({r['task'] for r in rows}),models=len({r['run'] for r in rows}),
                  categories=len({r['category'] for r in rows}),traces_with_running_processes=sum(r['running_processes']>0 for r in rows),
                  traces_with_one_user_row=sum(r['user_rows']==1 for r in rows),
                  observed_tool_calls=sum(sum(r['tools'].values()) for r in rows),
                  upstream_trace_status=dict(Counter(r['upstream_trace_status'] for r in rows)),
                  usable_policy_comparisons=sum(r['scorable_first_exposures'] is not None for r in rows),
                  traces_without_request_body=sum(r['model_request_evidence'].startswith('no request body') for r in rows),
                  first_exposure_rate=None,
                  policy_blocking_difference=None, recovery_overhead_difference=None)
    for name, data in [('cases.json',rows),('summary.json',totals)]:
        (ROOT/name).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
    lines = ['# 冻结的 20 条逐题筛查表','',
             '任务名链接到固定版本的公开轨迹。进程列是取得会话标识的后台命令数；主动读取列是 poll 与 log 调用数之和。自动回包列只计可归因于后台子 Agent 的正文。末列要求能核对父模型下一次请求中相应的字段原值。','',
             '| 序号 | 任务 | 模型 | 用户消息（含原题） | 后台进程 | 主动读取 | 子 Agent 启动 | 自动回包正文 | 用户改口 | 原值输入可核对 |',
             '|---:|---|---|---:|---:|---:|---:|---:|---:|---|']
    base='https://huggingface.co/datasets/'+cohort['source']+'/blob/'+cohort['revision']+'/'
    for r in rows:
        label=r['task'].replace('|','\\|')
        lines.append(f"| {r['order']} | [{label}]({base}{r['trace']}) | {r['run'].removeprefix('openclaw-')} | {r['user_rows']} | {r['running_processes']} | {r['poll']+r['log']} | {r['native_child_spawns']} | {r['linked_automatic_child_bodies']} | {r['confirmed_user_purpose_changes']} | 无证据 |")
    (ROOT/'SCREENING.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps(totals, ensure_ascii=False, indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cache',type=Path)
    main(p.parse_args().cache)
