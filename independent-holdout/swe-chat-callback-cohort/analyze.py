"""Replay the frozen ClaudeSet cohort without copying conversations into outputs."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE_SHA = "7a10fbda4cea04bd4649a3fe484c0612a821f95991d40e1aa5dcd248095a95ec"
BLOCK = re.compile(r"<task-notification>.*?</task-notification>", re.S)
POINTER = "Read the output file to retrieve the result[REDACTED]"
SESSION_KEYS = set("id project model git_branch claude_version start_time end_time turns stats contributor".split())
TURN_KEYS = set("index type summary user assistant usage timestamp".split())
CALL_KEYS = set("tool input is_error output stdout stderr".split())
ASSISTANT_KEYS = {"text", "thinking", "tool_calls"}
USAGE_KEYS = {"input_tokens", "output_tokens", "cache_read_input_tokens"}
STATS_KEYS = {"cache_read_tokens", "compacts", "exchanges", "input_tokens", "output_tokens", "tool_calls"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def check_freezes():
    for name in ["FREEZE.sha256", "COHORT-FREEZE.sha256"]:
        for line in (HERE / name).read_text().splitlines():
            expected, filename = line.split()
            check(digest((HERE / filename).read_bytes()) == expected, "Freeze changed: " + filename)


def schema(record, keys):
    check(isinstance(record, dict) and set(record) <= keys, "Unexpected export schema")


def prior_links(calls, identifier):
    mentioned = running = launched = False
    for call in calls:
        serialized = json.dumps(call)
        if identifier not in serialized:
            continue
        mentioned = True
        printed = str(call.get("output", "")) + "\n" + str(call.get("stdout", ""))
        if call["tool"] == "TaskOutput":
            running |= ("<task_id>" + identifier + "</task_id>" in printed and
                        "<status>running</status>" in printed)
        if call["tool"] in {"Bash", "Task"}:
            returned = re.search(r"\b(?:running in (?:the )?background with (?:ID|id)|background task id)\s*[:=]?\s*" +
                                 re.escape(identifier) + r"\b", printed, re.I)
            args = call["input"]
            explicit = isinstance(args, dict) and args.get("run_in_background") is True and identifier in printed
            launched |= bool(returned or explicit)
    return mentioned, running, launched


def analyze_session(row, rank, reviewed, metrics):
    schema(row, SESSION_KEYS)
    schema(row["stats"], STATS_KEYS)
    prior_calls, notices, ids = [], [], set()
    indices = [turn["index"] for turn in row["turns"]]
    check(indices == sorted(set(indices)), "Turn order is not unique")
    for turn in row["turns"]:
        schema(turn, TURN_KEYS)
        metrics["turn_" + turn["type"]] += 1
        if turn["type"] == "compact":
            check(set(turn) <= {"index", "type", "summary", "timestamp"}, "Unexpected compact turn")
            continue
        check(turn["type"] == "exchange", "Unknown turn type")
        schema(turn.get("usage") or {}, USAGE_KEYS)
        assistant = turn.get("assistant") or {}
        schema(assistant, ASSISTANT_KEYS)
        user = turn["user"]
        blocks = BLOCK.findall(user)
        if re.search(r"<task[-_]notification", user, re.I):
            check(blocks and user.strip().startswith("<task-notification>") and
                  all(line.strip() == POINTER for line in BLOCK.sub("", user).splitlines() if line.strip()),
                  "Manually review noncanonical notification or concurrent human instruction")
        for block in blocks:
            node = ET.fromstring(block)
            check([child.tag for child in node] == ["task-id", "output-file", "status", "summary"],
                  "Unreviewed callback shape")
            identifier, status = node.findtext("task-id"), node.findtext("status")
            check(identifier and status in {"completed", "failed"} and node.findtext("output-file"),
                  "Malformed callback")
            check(node.findtext("summary", "").startswith("Background command "), "Unknown notification source")
            if identifier in ids:
                continue
            ids.add(identifier)
            mentioned, running, launched = prior_links(prior_calls, identifier)
            notices.append(dict(turn=turn["index"], status=status, earlier_id_mention=mentioned,
                                matched_running_poll=running, matched_explicit_launch=launched))
        for call in assistant.get("tool_calls") or []:
            schema(call, CALL_KEYS)
            metrics["tool_calls"] += 1
            if call["tool"] in {"Task", "Bash"}:
                check(isinstance(call["input"], str), "Review structured launch parameters")
            prior_calls.append(call)
    review = reviewed.get(rank)
    check(bool(notices) == bool(review), "Cohort no longer matches manual adjudication")
    if notices:
        check([n["turn"] for n in notices] == review["notification_turns"], "Review window changed")
        check(not any(n["matched_explicit_launch"] for n in notices), "Revisit reviewed launch evidence")
    return dict(rank=rank, session_sha256=digest(row["id"].encode()), start_utc=row["start_time"],
                callbacks=notices, purpose_change=review["decision"] if review else "no_visible_callback",
                input_receipt="missing", first_obsolete_raw_delivery=None)


def run(path):
    check_freezes()
    check(digest(path.read_bytes()) == SOURCE_SHA, "Input is not the frozen release")
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    check(len({r["id"] for r in rows}) == len(rows), "Duplicate upstream IDs")
    def sort_key(row):
        stamp = datetime.fromisoformat(row["start_time"].replace("Z", "+00:00"))
        check(stamp.utcoffset() is not None, "Missing timezone")
        return stamp, row["id"]
    cohort = sorted(rows, key=sort_key)[-100:]
    review = {r["rank"]: r for r in json.loads((HERE / "review.json").read_text())}
    metrics = Counter()
    records = [analyze_session(row, rank, review, metrics) for rank, row in enumerate(cohort, 1)]
    notices = [n for row in records for n in row["callbacks"]]
    has_notice = sum(bool(row["callbacks"]) for row in records)
    confirmed = [row for row in records if row["purpose_change"] == "confirmed"]
    eligible = [row for row in confirmed if row["first_obsolete_raw_delivery"] is not None]
    result = dict(source_sha256=SOURCE_SHA, source_sessions=len(rows), cohort_sessions=len(records),
                  contributors=len({r["contributor"] for r in cohort}), first_start_utc=cohort[0]["start_time"],
                  last_start_utc=cohort[-1]["start_time"], native_callback_sessions=has_notice,
                  without_visible_callback=len(records)-has_notice, unique_callback_jobs=len(notices),
                  callback_status_counts=dict(Counter(n["status"] for n in notices)),
                  jobs_mentioned_in_previous_tool_records=sum(n["earlier_id_mention"] for n in notices),
                  jobs_with_prior_running_poll=sum(n["matched_running_poll"] for n in notices),
                  sessions_with_matched_explicit_launch_and_callback=sum(
                      any(n["matched_explicit_launch"] for n in row["callbacks"]) for row in records),
                  confirmed_purpose_change_sessions=len(confirmed),
                  possible_instruction_unresolved_sessions=sum(r["possible_related_instruction"] for r in review.values()),
                  changed_subset_missing_model_input_receipt=sum(row["input_receipt"] == "missing" for row in confirmed),
                  indeterminate_purpose_change_among_callback_sessions=sum(
                      row["purpose_change"] == "indeterminate" for row in records),
                  missing_model_input_receipt=sum(row["input_receipt"] == "missing" for row in records),
                  first_delivery_eligible_sessions=len(eligible),
                  first_delivery_hits=sum(row["first_obsolete_raw_delivery"] for row in eligible) if eligible else None,
                  export_counts=dict(metrics))
    return {"summary.json": result, "sessions.json": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--verify", action="store_true", help="Compare results to saved files without writing")
    args = parser.parse_args()
    files = run(args.source)
    for name, obj in files.items():
        rendered = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        out = HERE / name
        if args.verify:
            check(out.read_text() == rendered, "Result differs: " + name)
        else:
            out.write_text(rendered)
    print(json.dumps(files["summary.json"], indent=2, sort_keys=True))
