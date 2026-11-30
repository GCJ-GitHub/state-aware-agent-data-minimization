"""Audit publicly released OpenHands metadata. Do not export human conversation content."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
import pyarrow.parquet as pq

root = Path(__file__).resolve().parent
protocol_hash = (root / "FIELD-SITE-FREEZE.sha256").read_text().split()[0]
assert (
    hashlib.sha256((root / "field-site-protocol.json").read_bytes()).hexdigest()
    == protocol_hash
)
path = Path(sys.argv[1])
obs_keys = Counter()
counts = Counter()
for batch in pq.ParquetFile(path).iter_batches(
    batch_size=8, columns=["permissions", "trajectory"]
):
    for record in batch.to_pylist():
        counts["sessions"] += 1
        if record["permissions"] != "public":
            continue
        counts["public"] += 1
        events = record["trajectory"] or []
        reads = [e for e in events if e["source"] == "agent" and e["action"] == "read"]
        outputs = [
            e for e in events if e["source"] == "agent" and e["observation"] == "read"
        ]
        counts["read_sessions"] += bool(reads)
        counts["read_actions"] += len(reads)
        counts["read_observations"] += len(outputs)
        counts["timestamps_on_read_actions"] += sum(bool(e["timestamp"]) for e in reads)
        counts["timestamps_on_read_observations"] += sum(
            bool(e["timestamp"]) for e in outputs
        )
        for obs in outputs:
            extra = json.loads(obs["extras"] or "{}")
            obs_keys.update(extra.keys())
            parents = {
                extra[k]
                for k in ("cause", "cause_id", "action_id", "parent_id", "tool_call_id")
                if k in extra
            }
            matches = [
                r
                for r in reads
                if r["id"] in parents
                and r["timestamp"]
                and obs["timestamp"]
                and r["timestamp"] <= obs["timestamp"]
            ]
            counts["causally_joinable_reads"] += len(matches) == 1
            if len(matches) == 1:
                counts["joined_reads_with_user_message"] += any(
                    e["source"] == "user"
                    and e["action"] == "message"
                    and e["timestamp"]
                    and matches[0]["timestamp"] < e["timestamp"] < obs["timestamp"]
                    for e in events
                )
report = {
    "dataset": "OpenHands/openhands-feedback",
    "revision": "facf45600d625510b98222ec584a8c9ac59272a2",
    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    "counts": counts,
    "read_observation_extra_keys": obs_keys,
    "verified_business_outcomes": None,
    "model_receipt_timestamps": None,
    "exposure_and_policy_comparison": None,
}
(root / "field-site-summary.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(counts))
