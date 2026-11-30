"""Fetch pinned public traces to a cache outside this directory."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def fetch(cache, base, path):
    dest = cache / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        if dest.is_file():
            break
        try:
            with urllib.request.urlopen(base + path + '?download=true', timeout=80) as src:
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
                    shutil.copyfileobj(src, out)
                os.replace(out.name, dest)
        except OSError:
            if attempt == 2:
                raise
    with dest.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return dict(path=path, bytes=dest.stat().st_size, sha256=digest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    args = parser.parse_args()
    args.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    cohort = json.loads((ROOT/'cohort.json').read_text())
    base = 'https://huggingface.co/datasets/' + cohort['source'] + '/resolve/' + cohort['revision'] + '/'
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        manifest = list(pool.map(lambda p: fetch(args.cache, base, p), cohort['paths']))
    output = ROOT/'inputs.json'
    if output.exists() and json.loads(output.read_text()) != manifest:
        raise SystemExit('Pinned input digest mismatch')
    output.write_text(json.dumps(manifest, indent=2)+'\n')
    print(len(manifest), 'traces;', sum(x['bytes'] for x in manifest), 'bytes')
