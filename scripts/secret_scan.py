"""Conservative source/artifact scan; never prints a matched secret value."""
import re
import zipfile
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
patterns={
 'github_token':r'(?:gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{25,})',
 'service_secret':r'(?:sk-[A-Za-z0-9_-]{25,}|xox[baprs]-[A-Za-z0-9-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})',
 'internal_endpoint':r'https?://[^\s"\x27<>]*(?:xiaohongshu|rednote)[^\s"\x27<>]*',
 'private_home_path':r'/'+'Users'+r'/[^/\s"\x27]+/',
 'literal_bearer':r'(?i)\bBearer\s+[A-Za-z0-9._-]{24,}',
 'private_key':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----\s*\n[A-Za-z0-9+/=]{20,}',
 'literal_credential':r'''(?i)(?:api[_-]?key|secret|password|access[_-]?token)\s*[=:]\s*["']([A-Za-z0-9_-]{24,})["']''',
}
failures=[];scanned=0;archives_scanned=0
import hashlib,json,tarfile
from extract_research_archives import checked_members
archive_index_path=root/'artifacts/2026-11-23/ARCHIVE_MANIFEST.json'
archive_entries=json.loads(archive_index_path.read_text())['archives'] if archive_index_path.exists() else {}
archive_paths={entry['path']:entry for entry in archive_entries.values()}

# These generated figures and manuscript are text-extracted and scanned before
# publication. Require a matching reviewed digest for exactly these PDF paths.
paper_pdfs = {
    'paper/paper.pdf', 'paper/figures/exposure.pdf', 'paper/figures/mechanism.pdf',
    'paper/figures/backend-comparison.pdf', 'paper/figures/refund-sequence.pdf',
    'paper/figures/strong-call-stages.pdf',
}
publication = json.loads((root/'PUBLICATION_MANIFEST.json').read_text())
reviewed_pdf_digests = publication.get('reviewed_pdf_sha256', {})
pdfs_verified = 0
figure_png = 'paper/figures/tau-bench-return-trace.png'
reviewed_figure_digest = publication.get('reviewed_figure_png_sha256', {}).get(figure_png)
figures_verified = 0


def check_text(name,text):
    global scanned
    scanned+=1
    for label,pattern in patterns.items():
        if re.search(pattern,text):failures.append((name,label))

# Distributable ZIPs must mirror the separately scanned source files byte for byte.
# Compare names before opening members and never extract archive paths.
bundle_sources = {
    'paper/submission/submission-materials.zip': (root / 'paper', {'paper.pdf', 'latex-source.zip'}),
    'paper/latex-source.zip': (
        root / 'paper',
        {p.name for p in (root / 'paper').glob('*.tex')} | {
            'references.bib', 'figures/backend-comparison.pdf', 'figures/exposure.pdf',
            'figures/refund-sequence.pdf', 'figures/strong-call-stages.pdf',
            'figures/tau-bench-return-trace.png',
        },
    ),
    'independent-holdout/独立出题包.zip': (
        root / 'independent-holdout/author-packet', {'01-出题说明.md', '02-任务与答案模板.md'},
    ),
}


def matches_source_bundle(archive, directory, names):
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if bundle.comment or len(entries) != len(names) or set(bundle.namelist()) != names:
            return False
        for entry in entries:
            source = directory / entry.filename
            if entry.comment or entry.extra or entry.flag_bits & 1 or not source.is_file() or source.is_symlink():
                return False
            if entry.file_size != source.stat().st_size or bundle.read(entry) != source.read_bytes():
                return False
    return True


for f in root.rglob('*'):
    rel=f.relative_to(root)
    if not f.is_file() or any(x in rel.parts for x in ('.git','__pycache__','.venv','models','runs')):continue
    if f.name=='.env' or (f.name.startswith('.env.') and f.name!='.env.example'):
        failures.append((str(rel),'forbidden_env_file'));continue
    name=rel.as_posix()
    if name in bundle_sources:
        if not matches_source_bundle(f, *bundle_sources[name]):
            failures.append((name,'source_bundle_mismatch'))
        continue
    if name in paper_pdfs:
        data = f.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if not data.startswith(b'%PDF-') or reviewed_pdf_digests.get(name) != digest:
            failures.append((name, 'unreviewed_pdf'))
        else:
            pdfs_verified += 1
        continue
    if name == figure_png:
        data = f.read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or hashlib.sha256(data).hexdigest() != reviewed_figure_digest:
            failures.append((name, 'unreviewed_figure_png'))
        else:
            figures_verified += 1
        continue
    if name in archive_paths:
        entry=archive_paths[name]
        if hashlib.sha256(f.read_bytes()).hexdigest()!=entry['sha256']:
            failures.append((name,'archive_digest_mismatch'));continue
        with tarfile.open(f,'r:gz') as tar:
            members=checked_members(tar,entry)
            for member in members:
                try:text=tar.extractfile(member).read().decode('utf-8')
                except UnicodeDecodeError:
                    failures.append((name+'!'+member.name,'unexpected_binary_member'));continue
                check_text(name+'!'+member.name,text)
        archives_scanned+=1;continue
    try:text=f.read_text()
    except UnicodeDecodeError:
        failures.append((name,'unexpected_binary'));continue
    check_text(name,text)
if failures:
    for filename,label in failures:print(filename,label)
    raise SystemExit(1)
print('SECRET_SCAN_PASSED',scanned,'text files/members;',archives_scanned,'archives validated;', pdfs_verified, 'reviewed PDF hashes validated;', figures_verified, 'reviewed PNG hashes validated; no matched values printed')
