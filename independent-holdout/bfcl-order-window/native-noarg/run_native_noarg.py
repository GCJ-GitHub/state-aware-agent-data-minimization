"""Accept an explicitly named parameterless method with missing/null args. No other recovery."""
import argparse
import hashlib
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'native-schema'))
import run_native
import run

strict_canonical=run.canonical
def canonical(name,args,docs):
    if isinstance(name,str) and name in docs and args is None and not docs[name]['properties']:
        args={}
    return strict_canonical(name,args,docs)

if __name__=='__main__':
    run_native.validate()
    for line in (HERE/'FREEZE.sha256').read_text().splitlines():
        digest,path=line.split(maxsplit=1)
        if hashlib.sha256((HERE/path).read_bytes()).hexdigest()!=digest:
            raise ValueError(f'Changed frozen file: {path}')
    parser=argparse.ArgumentParser()
    parser.add_argument('--upstream',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=HERE/'results.jsonl')
    parser.add_argument('--verify',action='store_true')
    a=parser.parse_args()
    if a.out.resolve() in {(p/'results.jsonl').resolve() for p in [HERE.parent,run_native.HERE]}:
        parser.error('Separate results file required.')
    run.schema_text=run_native.documented_signatures
    run.canonical=canonical
    sys.argv=[sys.argv[0],'--upstream',str(a.upstream),'--out',str(a.out)]+(['--verify'] if a.verify else [])
    run.main()
