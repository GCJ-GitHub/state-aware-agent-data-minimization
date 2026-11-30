"""Select the predeclared, content-blind sample from a HF file index."""
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
REV = 'f2cafb4e53d0f5ae8edd2097c3b60276ecf2d04f'


def rank(name):
    return hashlib.sha256(('wildclaw-callback-screen-v1|' + name).encode()).hexdigest()


def select(index):
    assert index['sha'] == REV
    paths = [PurePosixPath(p) for p in index['files'] if p.startswith('traces/openclaw-') and p.endswith('.jsonl')]
    models = sorted({p.parent.name for p in paths}, key=rank)
    categories = sorted({p.name[:2] for p in paths}, key=rank)
    used = set()
    selected = []
    for i in range(20):
        model, category = models[i % len(models)], categories[i % len(categories)]
        options = [p for p in paths if p.parent.name == model and p.name[:2] == category and p.name not in used]
        choice = min(options, key=lambda p: rank(str(p)))
        used.add(choice.name)
        selected.append(str(choice))
    return dict(source='internlm/WildClawBench-Trajectories',revision=REV,
                population=len(paths),distinct_tasks=len({p.name for p in paths}),
                categories=len(categories),models=len(models),paths=selected)


if __name__ == '__main__':
    print(json.dumps(select(json.loads(Path(sys.argv[1]).read_text())), indent=2))
