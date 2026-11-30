"""Read only identifiers and clock presence from the upstream illustrative sample."""

import hashlib
import json
import sys
from pathlib import Path
import pyarrow.parquet as pq

path = Path(sys.argv[1])
cols = ["session.id", "data.created", "data.object", "data.role", "data.tool_call_id"]
rows = pq.ParquetFile(path).read(columns=cols).to_pylist()
entries = [r["data"] or {} for r in rows]
tool_results = [e for e in entries if e.get("role") == "tool"]
report = {
    "dataset": "risenlab/agentlogs",
    "commit": "39d14cb6239243c5c1324dfc08a06b5cf3def613",
    "source": "data/dataset-sample/agent_session_logs/part_00000_of_00001.parquet",
    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    "log_rows": len(rows),
    "sessions": len({r["session"]["id"] for r in rows}),
    "tool_entries": len(tool_results),
    "tool_entries_with_call_id": sum(bool(e.get("tool_call_id")) for e in tool_results),
    "tool_entries_with_created": sum(bool(e.get("created")) for e in tool_results),
    "dated_model_chunks": sum(
        e.get("object") == "chat.completion.chunk" and bool(e.get("created"))
        for e in entries
    ),
}
Path(__file__).with_name("agentlogs-sample-summary.json").write_text(
    json.dumps(report, indent=2) + "\n"
)
print(json.dumps(report))
