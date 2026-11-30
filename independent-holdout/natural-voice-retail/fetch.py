"""Retrieve only the public upstream retail results, native tick streams and policy events."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = "https://sierra-tau-bench-public.s3.amazonaws.com/submissions/"
RULES = json.loads((ROOT / "protocol.json").read_text())


def check_freeze():
    expected = (ROOT / "FREEZE.sha256").read_text().split()[0]
    assert hashlib.sha256((ROOT / "protocol.json").read_bytes()).hexdigest() == expected


def download(entry):
    url, path = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        for attempt in range(4):
            try:
                with (
                    urllib.request.urlopen(url, timeout=90) as source,
                    tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out,
                ):
                    try:
                        shutil.copyfileobj(source, out, length=256 * 1024)
                        length = source.headers.get("Content-Length")
                        if length and int(length) != out.tell():
                            raise IOError("Partial download")
                    except BaseException:
                        os.unlink(out.name)
                        raise
                os.replace(out.name, path)
                break
            except (OSError, TimeoutError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
    return {
        "url": url,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def collect(cache):
    check_freeze()
    entries, manifest = [], []
    for arm in ("primary", "secondary"):
        spec = RULES[arm]
        base = BASE + spec["submission"] + "/trajectories/" + spec["experiment"] + "/"
        meta_path = cache / arm / "results.json"
        manifest.append(download((base + "results.json", meta_path)))
        meta = json.loads(meta_path.read_text())
        assert (
            meta["info"]["git_commit"] == spec["git"]
            and len(meta["simulation_index"]) == spec["expected_n"]
        )
        for sim in meta["simulation_index"]:
            sid = sim["id"]
            entries.append(
                (base + "simulations/" + sid + ".json", cache / arm / (sid + ".json"))
            )
            if arm == "primary":
                key = (
                    "artifacts/task_"
                    + str(sim["task_id"])
                    + "/sim_"
                    + sid
                    + "/task.log"
                )
                entries.append((base + key, cache / arm / (sid + ".log")))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for i, result in enumerate(pool.map(download, entries)):
            manifest.append(result)
            if (i + 1) % 25 == 0:
                print(i + 1, "/", len(entries), flush=True)
    return sorted(manifest, key=lambda row: row["url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    rows = collect(args.cache)
    path = ROOT / "source-manifest.json"
    data = json.dumps(rows, indent=2) + "\n"
    if path.exists() and path.read_text() != data:
        raise SystemExit("Source bytes differ from the archived manifest")
    path.write_text(data)
    print("Verified", len(rows), "source objects")
