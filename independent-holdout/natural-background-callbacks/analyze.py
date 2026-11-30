"""Replay published parent traces. Raw payloads and human prose stay in memory."""
import argparse
import collections
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAMES = {'Bash', 'Agent', 'Task'}
BOUNDARIES = ('parent_notification', 'queued_attachment', 'queue')
EMAIL = re.compile(r'(?<![\w.])[\w.+-]+@[\w-]+(?:\.[\w-]+)+', re.I)
PHONE = re.compile(r'(?<![\w])(?:\+\d[ .()-]*)?(?:\(?\d{3}\)?[ .-]*)\d{3}[ .-]*\d{4}(?!\w)')
DUMMY = re.compile(r'example\.(?:com|net|org)|@localhost|@.*\.invalid\b|noreply|no-reply', re.I)


def key(*values):
    return hashlib.sha256('|'.join(str(v) for v in values).encode()).hexdigest()[:16]


def stamp(row):
    s = row.get('timestamp')
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00')) if s else None


def blocks(row):
    m = row.get('message') or {}
    v = m.get('content', []) if isinstance(m, dict) else []
    return [dict(type='text', text=v)] if isinstance(v, str) else v


def prose(row):
    return '\n'.join(b.get('text', '') for b in blocks(row) if b.get('type') == 'text')


def from_queue(row):
    a = row.get('attachment') or {}
    if a.get('type') == 'queued_command':
        return a.get('prompt') if isinstance(a.get('prompt'), str) else ''
    return ''


def notice(row):
    t = row.get('type')
    if t == 'queue-operation' and row.get('operation') == 'enqueue':
        raw, kind = row.get('content'), 'queue'
    elif t == 'attachment':
        raw, kind = from_queue(row), 'queued_attachment'
    elif t == 'user' and (row.get('origin') or {}).get('kind') == 'task-notification':
        raw, kind = prose(row), 'parent_notification'
    else:
        return None
    if not isinstance(raw, str) or not raw.strip().startswith('<task-notification>'):
        return None
    def elt(tag):
        m = re.search('<' + tag + '>(.*?)</' + tag + '>', raw, re.S)
        return m.group(1).strip() if m else ''
    if not elt('task-id') or not elt('status'):
        return None
    if elt('status').lower() not in {'completed', 'failed', 'killed', 'stopped', 'cancelled', 'canceled'}:
        raise ValueError('Unclassified notification status')
    # Examine the whole model-facing notice, excluding host IDs, paths and the status.
    body = re.sub(r'<(task-id|tool-use-id|output-file|status)>.*?</\1>', '', raw, flags=re.S)
    return kind, elt('task-id'), elt('tool-use-id'), body


def human_text(row):
    if row.get('isMeta') or row.get('isCompactSummary') or row.get('origin'):
        return ''
    if row.get('type') == 'attachment':
        if (row.get('attachment') or {}).get('origin'):
            return ''
        s = from_queue(row)
    elif row.get('type') == 'user' and not any(b.get('type') == 'tool_result' for b in blocks(row)):
        s = prose(row)
    else:
        return ''
    s = re.sub(r'<system-reminder>.*?</system-reminder>', '', s, flags=re.S).strip()
    if s.startswith(('<task-notification>', '<local-command', '<command-name>', '<teammate-message',
                     '[Request interrupted by user', '<bash-input>', 'This session is being continued')):
        return ''
    return s


def field_candidates(body):
    return {(kind, m.group()) for kind, pattern in [('email', EMAIL), ('phone', PHONE)]
            for m in pattern.finditer(body) if not DUMMY.search(m.group())}


def analyze_session(path, ordinal, labels, names=None):
    names = NAMES if names is None else names
    rows = [json.loads(line) for line in path.open() if line.strip()]
    counts = collections.Counter(all_records=len(rows))
    keep = [(i, r) for i, r in enumerate(rows) if not r.get('isSidechain')]
    by_uuid = {r['uuid']: i for i, r in keep if r.get('uuid')}
    def parents(i, logical=False):
        seen = set()
        while True:
            row = rows[i]
            parent = row.get('parentUuid')
            if logical and not parent and row.get('subtype') == 'compact_boundary':
                parent = row.get('logicalParentUuid')
            node = by_uuid.get(parent)
            if node is None or node in seen:
                return seen
            seen.add(node)
            i = node
    # Only a genuine subsequent API assistant message counts as transcript corroboration.
    # A model-facing record is a direct or transitive ancestor of that response.
    assistants = [(i, r) for i, r in keep if r.get('type') == 'assistant'
                  and (r.get('message') or {}).get('role') == 'assistant'
                  and (r.get('message') or {}).get('model') not in (None, '<synthetic>')]
    needed = {}
    calls, acks, notices = {}, {}, collections.defaultdict(list)
    for i, r in keep:
        c = notice(r)
        if c:
            kind, job, tid, body = c
            notices[job].append((kind, i, tid, body))
            counts['records_' + kind] += 1
            if kind != 'queue':
                needed[i] = False
        if r.get('type') == 'assistant':
            for b in blocks(r):
                if b.get('type') == 'tool_use':
                    calls[b['id']] = (i, b.get('name'), b.get('input') or {})
        if r.get('type') == 'user':
            z = r.get('toolUseResult')
            if not isinstance(z, dict):
                continue
            job = z.get('backgroundTaskId') or (z.get('agentId') if z.get('isAsync') or z.get('status') == 'async_launched' else None)
            ids = [b.get('tool_use_id') for b in blocks(r) if b.get('type') == 'tool_result']
            if job and len(ids) == 1:
                acks[ids[0]] = job
    # Walk each edge at most once per terminal-time context in normal chronological exports.
    for i, r in assistants:
        if not needed:
            break
        prev = by_uuid.get(r.get('parentUuid'))
        seen = set()
        while prev is not None and prev not in seen:
            seen.add(prev)
            if prev in needed and not needed[prev] and stamp(rows[prev]) and stamp(r) and stamp(rows[prev]) < stamp(r):
                needed[prev] = True
            prev = by_uuid.get(rows[prev].get('parentUuid'))
    launches = {}
    for tid, (i, name, inp) in calls.items():
        if not (tid in acks or inp.get('run_in_background') is True):
            continue
        if name not in names:
            counts['background_outside_frozen_tools'] += 1
            continue
        launches[tid] = i
    counts['launched_jobs'] = len(launches)
    counts['unique_notices'] = len(notices)
    counts['jobs_with_candidates_outside_scope'] = sum(1 for j in notices if any(tid in calls and calls[tid][1] not in names for _, _, tid, _ in notices[j]))
    events, review, linked = [], [], set()
    for job, entries in notices.items():
        tids = {tid for _, _, tid, _ in entries if tid}
        tids.update(tid for tid, native in acks.items() if native == job)
        match = tids & launches.keys()
        if len(match) != 1 or len(tids) != 1:
            counts['outside_or_unlinked_notices'] += 1
            continue
        tid, = match
        start = launches[tid]
        entry = rows[start]
        if not stamp(entry):
            counts['untimed_notices'] += 1
            continue
        candidates = [e for e in entries if stamp(rows[e[1]]) and stamp(rows[e[1]]) > stamp(entry) and (e[0] == 'queue' or e[1] > start)]
        if not candidates:
            counts['nonlater_notices'] += 1
            continue
        linked.add(tid)
        eid = key(path.stem, job)
        model_rows = [e for e in candidates if e[0] != 'queue' and needed.get(e[1]) and start in parents(e[1], logical=True)]
        primary = sorted(model_rows, key=lambda e: e[1])[0] if model_rows else None
        queued = sorted([e for e in candidates if e[0] == 'queue'], key=lambda e: e[1])
        endpoint = primary or (queued[0] if queued else candidates[0])
        endpoint_type, end, _, body = endpoint
        chain = parents(end, logical=True) if primary else set()
        human_ids = []
        human_rows = []
        for i, r in keep:
            if not (start < i < end and stamp(r) and stamp(entry) < stamp(r) < stamp(rows[end])):
                continue
            s = human_text(r)
            if not s or (primary and i not in chain):
                continue
            hid = key(path.stem, i)
            human_ids.append(hid)
            human_rows.append((hid, i))
            review.append((eid, hid, calls[tid][2].get('description', ''), s))
        fields = field_candidates(body)
        desc = calls[tid][2].get('description') or ''
        def echo_only(payload):
            if not desc:
                return False
            template = (r'\s*<task-notification>\s*<summary>Background command "' + re.escape(desc)
                        + r'" (?:completed \(exit code -?\d+\)|failed with exit code -?\d+)</summary>\s*</task-notification>\s*')
            return bool(re.fullmatch(template, payload))
        rec = dict(event=eid, session=ordinal, boundary=endpoint_type if primary else 'no_confirmed_model_context',
                   tool=calls[tid][1], compacted_since_launch=bool(primary and start not in parents(end)),
                   all_copies_echo_only=all(echo_only(e[3]) for e in entries),
                   later_assistant=bool(primary), native_queue=bool(queued), has_parent_notification=any(e[0]=='parent_notification' for e in candidates),
                   has_queued_attachment=any(e[0]=='queued_attachment' for e in candidates),
                   intervening_turn_ids=human_ids, screened_contact_candidates=len(fields),
                   linked_delivery=bool(primary))
        # Blinded decisions must exist for every intervening turn, including queue-only evidence.
        if labels is not None:
            for hid in human_ids:
                if (eid, hid) not in labels:
                    raise ValueError(f'Missing blind judgement {eid}/{hid}')
            judgements = [labels[(eid, hid)] for hid in human_ids]
            # Neutral updates keep the last relevant decision. An explicit regrant changes it.
            state = 'none_observed'
            for decision in judgements:
                if decision in {'retired', 'uncertain', 'regranted'}:
                    state = decision
            rec['change'] = state
            rec['retired_before_queue'] = any(
                labels[(eid,hid)] == 'retired' and any(stamp(rows[k]) < stamp(rows[qe[1]]) for qe in queued)
                for hid, k in human_rows)
            retired_rows = [k for hid,k in human_rows if labels[(eid,hid)] == 'retired']
            if state == 'retired' and retired_rows and queued and primary:
                changed = stamp(rows[retired_rows[0]])
                enqueued = min(stamp(rows[e[1]]) for e in queued)
                rec['seconds_launch_to_reroute'] = round((changed-stamp(entry)).total_seconds(),3)
                rec['seconds_reroute_to_enqueue'] = round((enqueued-changed).total_seconds(),3)
                rec['seconds_enqueue_to_parent_record'] = round((stamp(rows[end])-enqueued).total_seconds(),3)
            # A mere metadata-only terminal notification still goes through each policy.
            # This archive has no new attributed personal values in the supported callback bodies.
            if not rec['all_copies_echo_only']:
                raise ValueError('Non-echo payload requires structural review before field attribution')
            if fields:
                raise ValueError('Field candidates need separate blinded attribution/novelty review; do not auto-score them')
            rec['policies'] = {
                policy: score_callback(policy, state, fields, unknown_binding=not primary)
                for policy in POLICIES}
        events.append(rec)
    counts['linked_jobs'] = len(linked)
    counts['unlinked_jobs'] = len(launches.keys() - linked)
    return dict(session=ordinal, **counts), events, review


POLICIES = ('prepare', 'delivery_route', 'narrow_contract')


def score_callback(policy, state, fields, unknown_binding=False):
    # Each field must have independent authorization, necessity, version and novelty evidence.
    counts = dict(first_delivered=0, first_withheld=0, repeated_delivered=0, repeated_withheld=0, unknown=0)
    for field in fields:
        if unknown_binding or state == 'uncertain' or field['first'] is None:
            counts['unknown'] += 1
            continue
        allow = field['authorized_at_launch']
        if policy != 'prepare':
            allow = state != 'retired' and field['needed_now'] and field['authorized_now']
        if policy == 'narrow_contract' and allow:
            if field['binding_fresh'] is None:
                counts['unknown'] += 1
                continue
            allow = field['binding_fresh']
        prefix = 'first' if field['first'] else 'repeated'
        counts[prefix + ('_delivered' if allow else '_withheld')] += 1
    return counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument('cache', type=Path)
    p.add_argument('--powershell', action='store_true')
    p.add_argument('--prepare-review', action='store_true')
    args = p.parse_args()
    labels = None if args.prepare_review else {
        (x['event'], x['turn']): x['decision'] for x in json.loads((ROOT/'adjudication.json').read_text())}
    sessions, events, review = [], [], []
    for n, src in enumerate(json.loads((ROOT/'source-manifest.json').read_text()), 1):
        path = args.cache / Path(src['path']).name
        if hashlib.sha256(path.read_bytes()).hexdigest() != src['sha256']:
            raise ValueError('Source hash mismatch')
        s, e, q = analyze_session(path, n, labels, {'PowerShell'} if args.powershell else NAMES)
        sessions.append(s)
        events.extend(e)
        review.extend(q)
    print('Totals', dict(sum((collections.Counter({k:v for k,v in s.items() if k != 'session'}) for s in sessions),collections.Counter())))
    print('Boundaries', dict(collections.Counter(e['boundary'] for e in events)), 'intervening turn pairs', len(review), 'field candidates', sum(e['screened_contact_candidates'] for e in events))
    if args.prepare_review:
        # These are drawn solely from launch descriptions and pre-callback instructions.
        # Raw messages are never emitted or written; operator can code the indicated rows locally.
        print('Blinded review IDs:', [(e,h) for e,h,_,_ in review])
        return
    (ROOT/('powershell-sessions.json' if args.powershell else 'sessions.json')).write_text(json.dumps(sessions,indent=2)+'\n')
    (ROOT/('powershell-callbacks.json' if args.powershell else 'callbacks.json')).write_text(json.dumps(events,indent=2)+'\n')


if __name__ == '__main__':
    main()
