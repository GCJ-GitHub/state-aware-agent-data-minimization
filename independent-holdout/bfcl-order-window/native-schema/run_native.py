"""Frozen second cohort. Restore upstream parameter documentation for every advertised tool."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run

def documented_signatures(docs):
    lines = []
    for name,schema in sorted(docs.items()):
        parts=[]
        for key,param in schema['properties'].items():
            optional='' if key in schema.get('required',[]) else '?'
            desc=param.get('description','')
            parts.append(f"{key}{optional}:{param['type']} [{desc}]")
        lines.append(name+'('+', '.join(parts)+')')
    return '\n'.join(lines)

def validate():
    for line in (HERE/'FREEZE.sha256').read_text().splitlines():
        digest,path=line.split(maxsplit=1)
        if hashlib.sha256((HERE/path).read_bytes()).hexdigest()!=digest:
            raise ValueError(f'Changed frozen file: {path}')

if __name__=='__main__':
    validate()
    parser=argparse.ArgumentParser()
    parser.add_argument('--upstream',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=HERE/'results.jsonl')
    parser.add_argument('--verify',action='store_true')
    a=parser.parse_args()
    if a.out.resolve()==(HERE.parent/'results.jsonl').resolve():
        parser.error('Use a separate result file for the documented schema cohort.')
    run.schema_text=documented_signatures
    sys.argv=[sys.argv[0],'--upstream',str(a.upstream),'--out',str(a.out)]+(['--verify'] if a.verify else [])
    run.main()
