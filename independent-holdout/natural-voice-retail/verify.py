"""Check raw archive timing and matched decisions using independent interval calculations."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from analyze import project, FIELDS
from fetch import ROOT, check_freeze


def test_grants():
    a = {"city": "x", "zip": "a"}

    def write(name, status, city="x"):
        return dict(
            name=name,
            oid="O",
            obj={
                "order_id": "O",
                "status": status,
                "address": {"city": city, "zip": "a"},
            },
        )

    cases = [
        ([], set(), set()),
        ([write("cancel_pending_order", "canceled")], set(a), set(a)),
        ([write("modify_pending_order_payment", "pending")], set(), set()),
        ([write("modify_pending_order_address", "pending", "y")], {"city"}, {"city"}),
        (
            [
                write("modify_pending_order_address", "pending", "y"),
                write("modify_pending_order_address", "pending"),
            ],
            set(),
            {"city"},
        ),
    ]
    for changes, table, narrow in cases:
        status, touched, arms, stale = project(a, changes)
        assert (
            arms["prepare"] == set()
            and arms["table"] == table
            and arms["narrow"] == narrow
            and stale == table
        )
    assert project(a, [{"obj": None, "oid": "O"}]) is None


def verify(cache):
    check_freeze()
    test_grants()
    raw = [
        json.loads(s) for s in (ROOT / "trajectories.jsonl").read_text().splitlines()
    ]
    report = {}
    for cohort in ("primary", "secondary"):
        rows = [r for r in raw if r["cohort"] == cohort]
        checked = pairs = ties = elig = from_detection = 0
        for r in rows:
            source = json.loads((cache / cohort / (r["id"] + ".json")).read_text())
            assert (source["reward_info"]["reward"] == 1) == r["success"]
            candidates = []
            native_writes = []
            for tick in source["ticks"]:
                for side in ("user", "agent"):
                    responses = {row["id"]: row for row in tick[side + "_tool_results"]}
                    for call in tick[side + "_tool_calls"]:
                        oid = call["arguments"].get("order_id")
                        response = responses[call["id"]]
                        if (
                            not oid
                            or response.get("error")
                            or call["name"].startswith("get_")
                        ):
                            continue
                        if call["name"].startswith(
                            ("cancel_", "modify_", "exchange_", "return_")
                        ):
                            try:
                                value = json.loads(response["content"])
                            except ValueError:
                                if str(response["content"]).lower().startswith("error"):
                                    continue
                                raise
                            assert value["order_id"] == oid
                            native_writes.append(
                                (oid, call["id"], response["timestamp"])
                            )
                        else:
                            raise ValueError(("unclassified order tool", call["name"]))
            assert set(native_writes) == {
                (w["order_id"], w["call_id"], w["committed_by"])
                for w in r["state_events"]
            }
            for t in source["ticks"]:
                results = {v["id"]: v for v in t["agent_tool_results"]}
                for c in t["agent_tool_calls"]:
                    v = results[c["id"]]
                    if c["name"] != "get_order_details" or v["error"]:
                        continue
                    try:
                        obj = json.loads(v["content"])
                    except ValueError:
                        continue
                    if (
                        isinstance(obj, dict)
                        and obj.get("status") == "pending"
                        and any((obj.get("address") or {}).get(k) for k in FIELDS)
                    ):
                        candidates.append(c["id"])
            assert candidates == [v["call_id"] for v in r["address_reads"]]
            if cohort == "primary":
                for v in r["address_reads"]:
                    if not v["queued_at"]:
                        continue
                    elig += 1
                    # Independent wall-clock join. A logged ms timestamp bounds
                    # a [t,t+1ms) interval, so keep possible ties explicit.
                    lo = datetime.fromisoformat(v["result_at"])
                    end = datetime.fromisoformat(v["queued_at"])
                    hi = end + timedelta(milliseconds=1)
                    strict = set()
                    possible = set()
                    for order, call_id, timestamp in native_writes:
                        if order != v["order_id"]:
                            continue
                        when = datetime.fromisoformat(timestamp)
                        from_detection += (
                            datetime.fromisoformat(v["request_at"]) <= when < hi
                        )
                        if lo < when < end:
                            strict.add(call_id)
                        if lo <= when < hi:
                            possible.add(call_id)
                    matched = set(v.get("intervening_writes", []))
                    assert strict <= matched <= possible, (r["id"], v["call_id"])
                    pairs += len(strict)
                    ties += len(possible - strict)
            checked += 1
        report[cohort] = dict(
            independently_recounted=checked,
            verified_native_handoffs=elig if cohort == "primary" else None,
            strict_wall_clock_write_hits=pairs if cohort == "primary" else None,
            possible_rounding_ties=ties if cohort == "primary" else None,
            possible_writes_from_request_detection_to_enqueue=from_detection
            if cohort == "primary"
            else None,
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
