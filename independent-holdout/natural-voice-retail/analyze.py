"""Same-trace replay at Sierra's agent-connector handoff. No simulated clocks."""

import argparse
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from fetch import ROOT, RULES, check_freeze

FIELDS = [path.split(".")[-1] for path in RULES["field_paths"]]
ARMS = ("prepare", "table", "narrow")
DETECT = re.compile(r"Tool call detected: ([\w.-]+)\(([^)]+)\)")
QUEUE = re.compile(r"Queued tool result for call_id=(\S+)")
WRITES = {
    "cancel_pending_order",
    "modify_pending_order_address",
    "modify_pending_order_items",
    "modify_pending_order_payment",
    "return_delivered_order_items",
    "exchange_delivered_order_items",
}


def log_stamps(path):
    starts, queues = defaultdict(list), defaultdict(list)
    for line in path.open():
        if "Tool call detected:" in line:
            hit = DETECT.search(line)
            if hit:
                starts[hit[2]].append((hit[1], line[:23].replace(" ", "T")))
        elif "Queued tool result for call_id=" in line:
            hit = QUEUE.search(line)
            if hit:
                queues[hit[1]].append(line[:23].replace(" ", "T"))
    return starts, queues


def parse_value(result):
    s = result.get("content")
    if not isinstance(s, str):
        return s
    try:
        return json.loads(s)
    except ValueError:
        return s


def strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)
    elif isinstance(value, str) and value:
        yield value


def tool_events(ticks):
    events = []
    for i, t in enumerate(ticks):
        assert t["tick_id"] == i
        for side in ("user", "agent"):
            results = {r["id"]: r for r in t[side + "_tool_results"]}
            calls = t[side + "_tool_calls"]
            assert len(results) == len(calls) and set(results) == {
                c["id"] for c in calls
            }
            for j, c in enumerate(calls):
                r = results[c["id"]]
                obj = parse_value(r)
                oid = c["arguments"].get("order_id")
                events.append(
                    dict(
                        tick=i,
                        side=side,
                        pos=(i, 0 if side == "user" else 1, j),
                        name=c["name"],
                        oid=oid,
                        cid=c["id"],
                        obj=obj,
                        raw=r["content"],
                        err=bool(r.get("error"))
                        or (isinstance(obj, str) and obj.lower().startswith("error")),
                        ts=r["timestamp"],
                    )
                )
    return events


def address(snapshot):
    return {
        k: v
        for k, v in (snapshot.get("address") or {}).items()
        if k in FIELDS and isinstance(v, str) and v.strip()
    }


def project(initial, writes):
    """The route table recomputes the final state. The grant also tracks per-field changes."""
    latest = dict(initial)
    versions = Counter()
    status = "pending"
    touched = []
    for w in writes:
        obj = w["obj"]
        if (
            not isinstance(obj, dict)
            or obj.get("order_id") != w["oid"]
            or "status" not in obj
            or "address" not in obj
        ):
            return None
        new = address(obj)
        if w["name"] == "cancel_pending_order" and obj["status"].lower() not in (
            "cancelled",
            "canceled",
        ):
            return None
        versions.update(k for k in initial if new.get(k) != latest.get(k))
        if obj["status"] != status or new != latest:
            touched.append(w["name"])
        latest, status = new, obj["status"]
    table = {k for k in initial if status != "pending" or initial[k] != latest.get(k)}
    narrow = {k for k in initial if status != "pending" or versions[k] > 0}
    return status, touched, {"prepare": set(), "table": table, "narrow": narrow}, table


def reply_bytes(original, removed):
    if not isinstance(original, str):
        raise TypeError("expected upstream text payload")
    if not removed:
        return original.encode("utf-8")
    projected = json.loads(original)
    for field in removed:
        del projected["address"][field]
    return json.dumps(projected, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def stamp_delta(a, b):
    return (
        datetime.fromisoformat(b) - datetime.fromisoformat(a)
    ).total_seconds() * 1000


def session(sim, meta, folder, cohort):
    primary = cohort == "primary"
    ticks = sim["ticks"]
    ev = tool_events(ticks)
    starts, queues = log_stamps(folder / (sim["id"] + ".log")) if primary else ({}, {})
    reads, state_events, pairs = [], [], []
    writes = [e for e in ev if e["name"] in WRITES and not e["err"]]
    for w in writes:
        obj = w["obj"]
        state_events.append(
            {
                "tick": w["tick"],
                "call_id": w["cid"],
                "order_id": w["oid"],
                "tool": w["name"],
                "committed_by": w["ts"],
                "result_status": obj.get("status") if isinstance(obj, dict) else None,
            }
        )
    for e in ev:
        if e["name"] != "get_order_details" or e["side"] != "agent" or e["err"]:
            continue
        obj = e["obj"]
        if not isinstance(obj, dict) or obj.get("order_id") != e["oid"]:
            raise ValueError(("unrecognized order response", sim["id"], e["cid"]))
        initial = address(obj)
        if obj["status"] != "pending" or not initial:
            continue
        i = e["tick"]
        cid = e["cid"]
        event = {
            "tick": i,
            "order_id": e["oid"],
            "call_id": cid,
            "request_at": None,
            "result_at": e["ts"],
            "queued_at": None,
            "next_tick": None,
            "fields": sorted(initial),
            "timestamps": "missing",
            "later_agent_calls_in_tick": len(ticks[i]["agent_tool_calls"])
            - e["pos"][2]
            - 1,
            "next_user_calls": len(ticks[i + 1]["user_tool_calls"])
            if i + 1 < len(ticks)
            else None,
            "nearby_user_audio": bool(
                (ticks[i].get("user_chunk") or {}).get("contains_speech")
            ),
            "nearby_user_text": (ticks[i].get("user_chunk") or {}).get("content") or "",
            "decisions": None,
        }
        reads.append(event)
        if i + 1 >= len(ticks):
            continue
        event["next_tick"] = i + 1
        if primary:
            start = starts.get(cid, [])
            end = queues.get(cid, [])
            if len(start) != 1 or len(end) != 1 or start[0][0] != e["name"]:
                continue
            event.update(
                request_at=start[0][1], queued_at=end[0], timestamps="native-adapter"
            )
            if (
                stamp_delta(start[0][1], e["ts"]) < -1
                or stamp_delta(e["ts"], end[0]) < -1
            ):
                raise ValueError(("time runs backwards", cid))
            # Tie at milliseconds is settled by native scheduler order; check the
            # interval against the next tick to avoid silently assuming an enqueue.
            upper = ticks[i + 1]["timestamp"]
            upper_us = (
                datetime.fromisoformat(upper).timestamp()
                + ticks[i + 1]["wall_clock_duration_seconds"]
            )
            if (
                datetime.fromisoformat(end[0]).timestamp()
                < datetime.fromisoformat(upper).timestamp() - 0.001
                or datetime.fromisoformat(end[0]).timestamp() > upper_us + 0.010
            ):
                raise ValueError(("queue outside expected tick", cid))
            pairs.append(round(stamp_delta(start[0][1], end[0]), 3))
        else:
            event["timestamps"] = "native-tick-order"
        intervening = [
            w
            for w in writes
            if w["oid"] == e["oid"] and e["pos"] < w["pos"] < (i + 1, 1, -1)
        ]
        event["intervening_writes"] = [w["cid"] for w in intervening]
        outcome = project(initial, intervening)
        if outcome is None:
            continue
        status, touched, removed, unneeded = outcome
        prior = set()
        if unneeded:
            # Earlier native tool payloads only count after a previous handoff.
            # Absent a positive witness in complete model history, use "unknown".
            for old in ev:
                if (
                    old["side"] == "agent"
                    and old["tick"] < i
                    and (not primary or len(queues.get(old["cid"], [])) == 1)
                ):
                    prior.update(strings(old["obj"]))
            for t in ticks[:i]:
                words = ((t.get("user_chunk") or {}).get("content") or "").strip()
                if words:
                    prior.add(words)
        event["original_payload_sha256"] = hashlib.sha256(
            reply_bytes(e["raw"], set())
        ).hexdigest()
        event.update(
            status_at_handoff=status,
            purpose_invalid=status != "pending",
            address_value_changes=sorted(
                k for k in initial if k in removed["narrow"] and status == "pending"
            ),
            transitions=touched,
            decisions={},
        )
        for arm in ARMS:
            stale = unneeded - removed[arm]
            projected = reply_bytes(e["raw"], removed[arm])
            digest = hashlib.sha256(projected).hexdigest()
            event["decisions"][arm] = {
                "payload_sha256": digest,
                "withheld": sorted(removed[arm]),
                "excess": sorted(stale),
                "first": [],
                "repeat": sorted(k for k in stale if initial[k] in prior),
                "unknown_prior": sorted(k for k in stale if initial[k] not in prior),
            }
    loss_writes = [
        w
        for w in state_events
        if isinstance(w["result_status"], str)
        and (
            (
                w["tool"] == "cancel_pending_order"
                and w["result_status"].lower() in ("cancelled", "canceled")
            )
            or (
                w["tool"] == "modify_pending_order_items"
                and w["result_status"].lower() != "pending"
            )
        )
    ]
    later_structural = [
        w["call_id"]
        for w in loss_writes
        if any(
            r["order_id"] == w["order_id"]
            and r["next_tick"] is not None
            and r["next_tick"] <= w["tick"]
            for r in reads
        )
    ]
    following = []
    for w in state_events:
        if not w["result_status"] or w["result_status"] == "pending":
            continue
        prior = [
            r
            for r in reads
            if r["order_id"] == w["order_id"]
            and r["queued_at"]
            and r["tick"] < w["tick"]
            and stamp_delta(r["queued_at"], w["committed_by"]) > 0
        ]
        if prior:
            last = prior[-1]
            following.append(
                {
                    "from_read": last["call_id"],
                    "to_write": w["call_id"],
                    "ms_after_handoff": round(
                        stamp_delta(last["queued_at"], w["committed_by"]), 3
                    ),
                }
            )
    task = next(t for t in meta["tasks"] if t["id"] == sim["task_id"])
    return {
        "cohort": cohort,
        "id": sim["id"],
        "task_id": sim["task_id"],
        "request": task["user_scenario"]["instructions"],
        "success": sim["reward_info"]["reward"] == 1,
        "termination": sim["termination_reason"],
        "n_order_lookups": sum(
            e["side"] == "agent" and e["name"] == "get_order_details" for e in ev
        ),
        "tools": sum(e["side"] == "agent" for e in ev),
        "state_events": state_events,
        "address_reads": reads,
        "request_to_queue_ms": pairs,
        "later_nonpending": following,
        "native_purpose_loss_writes": [w["call_id"] for w in loss_writes],
        "native_cancellations": sum(
            w["tool"] == "cancel_pending_order" for w in loss_writes
        ),
        "later_structural": later_structural,
    }


def summarize(rows):
    out = {}
    for subset, group in [
        ("all", rows),
        ("successful", [r for r in rows if r["success"]]),
    ]:
        flat = [e for r in group for e in r["address_reads"]]
        ok = [e for e in flat if e["decisions"] is not None]
        ms = sorted(v for r in group for v in r["request_to_queue_ms"])
        arms = {}
        for arm in ARMS:
            intact = [
                r
                for r in group
                if all(
                    e["decisions"] is not None
                    and e["decisions"][arm]["payload_sha256"]
                    == e["original_payload_sha256"]
                    for e in r["address_reads"]
                )
            ]
            arms[arm] = dict(
                fields={
                    k: sum(len(e["decisions"][arm][k]) for e in ok)
                    for k in ("withheld", "excess", "first", "repeat", "unknown_prior")
                },
                trajectories_with_excess=sum(
                    any(
                        bool(e["decisions"] and e["decisions"][arm]["excess"])
                        for e in r["address_reads"]
                    )
                    for r in group
                ),
                intact=len(intact),
                preserved_passes=sum(r["success"] for r in intact),
                observed_tool_calls_in_intact=sum(r["tools"] for r in intact),
                induced_recovery_calls_on_intact=0,
                live_policy_outcome=None,
            )
        out[subset] = dict(
            sessions=len(group),
            distinct_tasks=len({r["task_id"] for r in group}),
            tool_calls=sum(r["tools"] for r in group),
            target_reads_with_later_tool_in_same_tick=sum(
                e["later_agent_calls_in_tick"] > 0 for e in ok
            ),
            target_reads_with_early_next_user_call=sum(
                bool(e["next_user_calls"]) for e in ok
            ),
            order_lookups=sum(r["n_order_lookups"] for r in group),
            sessions_with_reads=sum(bool(r["address_reads"]) for r in group),
            eligible_reads=len(flat),
            confirmed_boundaries=len(ok),
            field_instances=sum(len(e["fields"]) for e in ok),
            writes=sum(len(r["state_events"]) for r in group),
            sessions_with_writes=sum(bool(r["state_events"]) for r in group),
            sessions_with_native_purpose_loss_anytime=sum(
                bool(r["native_purpose_loss_writes"]) for r in group
            ),
            native_cancellations=sum(r["native_cancellations"] for r in group),
            sessions_with_native_cancellation=sum(
                bool(r["native_cancellations"]) for r in group
            ),
            sessions_with_loss_after_observed_read=sum(
                bool(r["later_structural"]) for r in group
            ),
            sessions_with_later_nonpending=sum(
                bool(r["later_nonpending"]) for r in group
            ),
            within_window_native_writes=sum(
                len(e.get("intervening_writes", [])) for e in ok
            ),
            sessions_with_purpose_loss=sum(
                any(e.get("purpose_invalid") for e in r["address_reads"]) for r in group
            ),
            pending_read_with_concurrent_user_audio=sum(
                e["nearby_user_audio"] for e in ok
            ),
            request_to_queue_median_ms=statistics.median(ms) if ms else None,
            request_to_queue_max_ms=max(ms, default=None),
            policy=arms,
        )
    return out


def main(cache):
    check_freeze()
    raw_manifest = json.loads((ROOT / "source-manifest.json").read_text())
    indexed = {x["url"]: x for x in raw_manifest}
    from fetch import BASE

    all_rows = []
    overview = {}
    for cohort in ("primary", "secondary"):
        spec = RULES[cohort]
        folder = cache / cohort
        base = BASE + spec["submission"] + "/trajectories/" + spec["experiment"] + "/"

        def verified(path, key):
            if (
                hashlib.sha256(path.read_bytes()).hexdigest()
                != indexed[base + key]["sha256"]
            ):
                raise ValueError(f"archive mismatch: {key}")

        verified(folder / "results.json", "results.json")
        meta = json.loads((folder / "results.json").read_text())
        rows = []
        for entry in meta["simulation_index"]:
            sid = entry["id"]
            f = folder / (sid + ".json")
            verified(f, "simulations/" + sid + ".json")
            if cohort == "primary":
                verified(
                    folder / (sid + ".log"),
                    "artifacts/task_"
                    + str(entry["task_id"])
                    + "/sim_"
                    + sid
                    + "/task.log",
                )
            source = json.loads(f.read_text())
            assert (
                source["id"] == sid
                and source["reward_info"]["reward"] == entry["reward"]
                and source["task_id"] == entry["task_id"]
            )
            rows.append(session(source, meta, folder, cohort))
        assert len(rows) == spec["expected_n"] == len(set(r["id"] for r in rows))
        all_rows += rows
        overview[cohort] = summarize(rows)
    (ROOT / "trajectories.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in all_rows)
    )
    (ROOT / "summary.json").write_text(json.dumps(overview, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    main(p.parse_args().cache)
