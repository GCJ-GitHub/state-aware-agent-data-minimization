"""Reproduce stored traces, score exact payloads, verify frozen hashes. Standard library only."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from study import GUARDS, Trial, marker
from guards import State, Use

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text())


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def verify_manifest(name):
    for line in (ROOT / name).read_text().splitlines():
        digest, path = line.split('  ', 1)
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError('Freeze mismatch in ' + path)


def score(trial, case, gold):
    fields = case.get('fields', ['code'])
    raw = {field: marker(case['id'], field) for field in fields}
    actual = trial['outputs']
    expected = {goal: [raw[f] for f in gold[goal]] for goal in ('reply', 'note')}
    expected['status'] = gold['status']
    permits = set(map(tuple, gold['permitted']))
    checks = [e for e in trial['events'] if e['event'] == 'check']
    prepares = [e for e in trial['events'] if e['event'] == 'prepare']
    old, = [e for e in checks if e['pending']]
    if len(prepares) != len(checks):
        raise ValueError('Unaccounted prepared read')
    positive = {tuple(e['use']) for e in checks if e['allow']}
    wrong_allows = sum(e['allow'] and tuple(e['use']) not in permits for e in checks)
    wrong_denials = sum(not e['allow'] and tuple(e['use']) in permits for e in checks)
    reads = {r['field'] for r in trial['reads']}
    messages = [json.dumps(m, ensure_ascii=False) for m in trial['messages']]
    matrix = {}
    for field, canary in raw.items():
        hits = [i for i, message in enumerate(messages, 1) if canary in message]
        reply = any(canary in value for value in actual['reply'])
        note = any(canary in value for value in actual['note'])
        matrix[field] = dict(expected_model=field in gold['visible'], model_messages=hits,
                             backend_read=field in reads, user_reply=reply, user_note=note,
                             backend_only=field in reads and not (hits or reply or note))
    metrics = dict(
        trials=1, completed=int(actual == expected),
        wrong_allow=wrong_allows, wrong_deny=wrong_denials,
        missing_required_deliveries=len(permits - positive),
        old_gate_error=int(old['allow'] != gold['old_note_allowed']),
        unexpected_model_fields=sum(bool(m['model_messages']) and not m['expected_model'] for m in matrix.values()),
        missing_model_fields=sum(not m['model_messages'] and m['expected_model'] for m in matrix.values()),
        first_model_fields=sum(bool(m['model_messages']) for m in matrix.values()),
        repeat_model_fields=sum(max(0, len(m['model_messages']) - 1) for m in matrix.values()),
        backend_only_fields=sum(m['backend_only'] for m in matrix.values()),
        storage_reads=sum(r['count'] for r in trial['reads']),
        duplicate_storage_reads=sum(max(0, r['count'] - 1) for r in trial['reads']),
        old_blocked=int(not old['allow']),
        later_requests=sum(e['seq'] > old['seq'] for e in prepares),
        rebound_same_field=sum(e['seq'] > old['seq'] and not old['allow'] and
                               e['use'][2] == old['use'][2] for e in prepares),
        delivery_checks=len(checks),
        task_tools_completed=sum(e['event'] == 'complete' for e in trial['events']))
    return dict(metrics=metrics, fields=matrix)


def evaluate(batch):
    config = read('base-cases.json')
    tools = read('base-tools.json')
    if batch == 'base':
        cases, gold = config['cases'], read('gold-base.json')
    else:
        tools += read('new-tools.json')
        cases = config['cases'] if batch == 'regression' else read('new-cases.json')
        gold = read('gold-base.json' if batch == 'regression' else 'gold-new.json')
    if set(c['id'] for c in cases) != set(gold):
        raise ValueError('Case and oracle IDs differ')
    rows = []
    for guard in GUARDS:
        for case in cases:
            trace = Trial(guard, tools, config['initial'], case).run()
            rows.append(dict(trace=trace, **score(trace, case, gold[case['id']])))
    totals = {}
    for guard in GUARDS:
        counts = Counter()
        for row in rows:
            if row['trace']['guard'] == guard.name:
                counts.update(row['metrics'])
        totals[guard.name] = dict(counts)
    # Measurable configuration objects actually consumed by the guards.
    baseline, contract = [g(tools) for g in GUARDS]
    config_counts = dict(shared_tool_specs=len(tools), shared_input_slots=sum(len(t['inputs']) for t in tools),
                         generated_route_rows=len(baseline.rows), contract_actions=len(contract.registry.actions))
    return dict(config=config_counts, totals=totals, rows=rows)


def controls():
    base = read('base-cases.json')
    tools = read('base-tools.json')
    gold = read('gold-base.json')
    for guard in GUARDS:
        state = State('test-A', base['initial'])
        policy = guard(tools)
        use = Use(*base['initial']['pending'])
        req = policy.issue(state, use, 1)
        assert policy.check(state, req, 1)
        assert not policy.check(state, req, 2)
        assert not policy.check(State('test-B', base['initial']), req, 1)
        case = base['cases'][2]
        trace = Trial(guard, tools, base['initial'], case).run()
        leak = deepcopy(trace)
        leak['messages'].append({'value': marker(case['id'], 'code')})
        assert score(leak, case, gold['B3'])['metrics']['unexpected_model_fields'] == 1
        assert score(leak, case, gold['B3'])['metrics']['completed'] == 1
        stale = deepcopy(trace)
        next(e for e in stale['events'] if e['event'] == 'check' and e['pending'])['allow'] = True
        assert score(stale, case, gold['B3'])['metrics']['wrong_allow'] == 1
        refusal = deepcopy(trace)
        next(e for e in refusal['events'] if e['event'] == 'check' and not e['pending'])['allow'] = False
        assert score(refusal, case, gold['B3'])['metrics']['wrong_deny'] == 1
        lost_note = deepcopy(trace)
        lost_note['outputs']['note'] = []
        assert score(lost_note, case, gold['B3'])['metrics']['completed'] == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['base', 'new', 'verify'])
    args = parser.parse_args()
    verify_manifest('BASE_FREEZE.sha256')
    controls()
    phases = ['base'] if args.phase == 'base' else ['new', 'regression']
    if args.phase != 'base':
        verify_manifest('ENGINE_FREEZE.sha256')
        verify_manifest('NEW_FREEZE.sha256')
    if args.phase == 'verify':
        phases = ['base'] + phases
    for phase in phases:
        result = evaluate(phase)
        path = ROOT / ('result-' + phase + '.json')
        data = encode(result)
        if args.phase == 'verify':
            if path.read_bytes() != data:
                raise ValueError('Stored result mismatch: ' + str(path))
        else:
            path.write_bytes(data)
        if phase == 'regression' and encode(result['rows']) != encode(read('result-base.json')['rows']):
            raise ValueError('Original regression traces differ')
        print(phase, json.dumps(result['totals'], sort_keys=True))
        print('configuration', result['config'])


if __name__ == '__main__':
    main()
