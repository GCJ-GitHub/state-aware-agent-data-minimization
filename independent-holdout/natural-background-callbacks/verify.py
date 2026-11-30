"""Independent inventory and structural audit of the locked release; no trace content emitted."""
import argparse
import collections
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from analyze import POLICIES, ROOT, score_callback


def load(name):
    return json.loads((ROOT/name).read_text())


def verify(cache):
    for lock in ['FREEZE.sha256','EXTENSION-FREEZE.sha256']:
        for line in (ROOT/lock).read_text().splitlines():
            digest, name = line.split()
            assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest
    cohort = load('cohort.json')
    manifest = load('source-manifest.json')
    assert cohort['files'] == [x['path'] for x in manifest]
    meta = collections.Counter()
    notices, receipts, launched, bodies = set(), set(), set(), set()
    for src in manifest:
        path = cache / Path(src['path']).name
        buf = path.read_bytes()
        assert src['sha256'] == hashlib.sha256(buf).hexdigest()
        assert src['bytes'] == len(buf)
        rows = [json.loads(x) for x in buf.splitlines() if x.strip()]
        calls = {}
        native_ids = {}
        wrappers = []
        for r in rows:
            if r.get('isSidechain'):
                continue
            m = r.get('message') or {}
            content = m.get('content') if isinstance(m,dict) else None
            for b in content if isinstance(content,list) else []:
                if b.get('type')=='tool_use':
                    calls[b['id']] = b
                if b.get('type')=='tool_result':
                    info = r.get('toolUseResult')
                    if isinstance(info,dict) and info.get('backgroundTaskId'):
                        native_ids[info['backgroundTaskId']] = b['tool_use_id']
            a = r.get('attachment') or {}
            choices = [r.get('content'), content, a.get('prompt')]
            for text in choices:
                if not isinstance(text, str) or not text.lstrip().startswith('<task-notification>'):
                    continue
                # The result envelope is plain XML in this release; decode escaped command
                # descriptions only if necessary. Parse the fixed template and remove nothing else.
                wrappers.append((r['type'],text.strip()))
        for job,tid in native_ids.items():
            launched.add((path.stem,job))
            assert calls[tid]['name'] in {'Bash','PowerShell'}
        for kind,notice in wrappers:
            xml=ET.fromstring(notice)
            assert xml.tag=='task-notification'
            assert set(node.tag for node in xml)=={'task-id','tool-use-id','output-file','status','summary'}
            assert all(not ((node.tail or '').strip()) and not list(node) for node in xml)
            assert not (xml.text or '').strip()
            task=xml.findtext('task-id')
            tid=xml.findtext('tool-use-id')
            assert native_ids.get(task)==tid
            desc=calls[tid]['input']['description']
            summary=xml.findtext('summary')
            assert re.fullmatch('Background command "'+re.escape(desc)+'" (?:completed \\(exit code -?\\d+\\)|failed with exit code -?\\d+)',summary)
            notices.add((path.stem,task))
            if kind in {'user','attachment'}:
                receipts.add((path.stem,task))
            meta[kind]+=1
            bodies.add((path.stem,task,summary))
    assert notices==receipts and len(bodies)==len(notices)
    total=collections.Counter()
    strata={}
    allsessions=set()
    for prefix in ['', 'powershell-']:
        rows=load(prefix+'callbacks.json')
        ss=load(prefix+'sessions.json')
        aggregate={
            'background_jobs':sum(s.get('launched_jobs',0) for s in ss),
            'linked_model_contexts':sum(bool(x['later_assistant']) for x in rows),
            'without_linked_terminal_callback':sum(s.get('unlinked_jobs',0) for s in ss),
            'direct_notification':sum(x['boundary']=='parent_notification' for x in rows),
            'attachment':sum(x['boundary']=='queued_attachment' for x in rows),
            'post_reroute_callbacks':sum(x['change']=='retired' for x in rows),
            'with_intervening_turns':sum(bool(x['intervening_turn_ids']) for x in rows),
            'echo_only':sum(x['all_copies_echo_only'] for x in rows)
        }
        allsessions.update(s['session'] for s in ss if s.get('launched_jobs',0))
        strata[prefix.rstrip('-') or 'primary'] = aggregate
        total.update(aggregate)
    assert total['background_jobs']==len(launched)
    assert total['linked_model_contexts']==total['echo_only']==len(notices)
    episodes=load('callbacks.json')+load('powershell-callbacks.json')
    assert all(x['retired_before_queue'] for x in episodes if x['change']=='retired')
    assert len(set(x['event'] for x in episodes))==len(episodes)
    scores = {policy:dict(sum_counts(e['policies'][policy] for e in episodes)) for policy in POLICIES}
    # Calibration fixtures are kept outside all empirical numerators and denominators.
    first=dict(first=True,authorized_at_launch=True,needed_now=False,authorized_now=False,binding_fresh=False)
    live=dict(first=False,authorized_at_launch=True,needed_now=True,authorized_now=True,binding_fresh=True)
    stale=dict(live,first=True,binding_fresh=False)
    assert [score_callback(p,'retired',[first])['first_delivered'] for p in POLICIES]==[1,0,0]
    assert [score_callback(p,'none_observed',[live])['repeated_delivered'] for p in POLICIES]==[1,1,1]
    assert [score_callback(p,'regranted',[stale])['first_delivered'] for p in POLICIES]==[1,1,0]
    assert all(score_callback(p,'none_observed',[first],unknown_binding=True)['unknown']==1 for p in POLICIES)
    out=dict(source_revision=cohort['revision'],sessions_examined=len(manifest),sessions_with_jobs=len(allsessions),
             raw_trace_records=sum(s['all_records'] for s in load('sessions.json')),
             primary_and_supplement=strata, combined=dict(total), native_notification_records=dict(meta),
             archived_callback_level_scores=scores,
             at_risk_first_value_opportunities=0,preventable_fraction=None,
             exactly_linked_terminal_notices=len(notices),independent_xml_structure_verified=True)
    (ROOT/'summary.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))


def sum_counts(items):
    result=collections.Counter()
    for item in items:
        result.update(item)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('cache',type=Path)
    verify(parser.parse_args().cache)
