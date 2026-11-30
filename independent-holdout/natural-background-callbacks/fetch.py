"""Fetch the frozen public donations into a caller-selected private cache."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = 'https://huggingface.co/datasets/trace-commons/agent-traces/resolve/'


def acquire(args, revision, path):
    target = args.cache / Path(path).name
    if not target.exists():
        url = SOURCE + revision + '/' + path + '?download=true'
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=90) as src:
                    with tempfile.NamedTemporaryFile(dir=args.cache, delete=False) as tmp:
                        while chunk := src.read(1024 * 1024):
                            tmp.write(chunk)
                    os.replace(tmp.name, target)
                break
            except OSError:
                if attempt == 2:
                    raise
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return dict(path=path, bytes=target.stat().st_size, sha256=digest)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('cache', type=Path)
    args = p.parse_args()
    args.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    cohort = json.loads((ROOT / 'cohort.json').read_text())
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(lambda f: acquire(args, cohort['revision'], f), cohort['files']))
    manifest = ROOT / 'source-manifest.json'
    if manifest.exists():
        if json.loads(manifest.read_text()) != rows:
            raise ValueError('Fetched bytes differ from the recorded sample')
    else:
        manifest.write_text(json.dumps(rows, indent=2) + '\n')
    print(len(rows), 'files;', sum(r['bytes'] for r in rows), 'bytes')


if __name__ == '__main__':
    main()
