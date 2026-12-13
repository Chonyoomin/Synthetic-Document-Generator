import argparse
import hashlib
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ('agents', 'generation_agents', 'app', 'docs', 'samples', 'scripts', 'src/synthetic_agents', 'tests')
TOP_LEVEL = ('AGENTS.md', '.env.example', 'mcp.json', 'plugin.json', 'pyproject.toml')
EXCLUDED_NAMES = {'.DS_Store', '__pycache__', '.pytest_cache', '.git', '.venv', '.runtime', 'build', 'dist', 'data', 'drafts', 'memory', 'output', 'tmp'}
EXCLUDED_SUFFIXES = {'.pyc', '.pyo', '.zip', '.sqlite', '.db'}
GITIGNORE = '''.venv/
.runtime/
__pycache__/
*.py[cod]
*.egg-info/
.pytest_cache/
.env
.env.*
!.env.example
build/
dist/
data/
drafts/
memory/
output/
tmp/
*.zip
.DS_Store
'''


def archive_info(name):
    info = ZipInfo(name, (2026, 12, 10, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    return info


def source_files():
    selected = [ROOT / name for name in TOP_LEVEL]
    for name in FOLDERS:
        folder = ROOT / name
        selected.extend(path for path in folder.rglob('*') if path.is_file())
    for path in sorted(selected):
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_NAMES or part.endswith('.egg-info') for part in relative.parts):
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES or path.name.startswith('.env') and path.name != '.env.example':
            continue
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != ROOT):
            raise ValueError(f'Symlink in package source: {relative}')
        if not path.is_file():
            raise FileNotFoundError(relative)
        yield relative.as_posix(), path.read_bytes()


def package(output):
    readme_source = ROOT / 'GITHUB_README.md'
    if not readme_source.is_file():
        readme_source = ROOT / 'README.md'
    entries = {name: content for name, content in source_files()}
    entries['README.md'] = readme_source.read_bytes()
    entries['.gitignore'] = GITIGNORE.encode()
    required = ('AGENTS.md', 'agents/intake.md', 'agents/coder.md', 'agents/reviewer.md',
                'agents/documenter.md', 'generation_agents/README.md',
                'generation_agents/generation-workflow.png', 'agents/building-workflow.png',
                'samples/sample_personas.json', 'samples/sample_output_data.json',
                'app/synthdoc/__main__.py', 'src/synthetic_agents/workflow.py')
    missing = [name for name in required if name not in entries]
    if missing:
        raise ValueError(f'Missing package files: {missing}')
    manifest = ''.join(f'{hashlib.sha256(content).hexdigest()}  {name}\n' for name, content in sorted(entries.items()))
    entries['MANIFEST.sha256'] = manifest.encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'w') as archive:
        for name, content in sorted(entries.items()):
            if name.startswith('/') or '..' in Path(name).parts or not re.fullmatch(r'[\w./+ -]+', name):
                raise ValueError(f'Unsafe archive path: {name}')
            archive.writestr(archive_info('synthetic-document-generator/' + name), content)
    with ZipFile(output) as archive:
        if archive.testzip():
            raise ValueError('ZIP integrity check failed')
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description='Create a clean GitHub source ZIP')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'synthetic-document-generator-github-20261210.zip')
    args = parser.parse_args()
    count = package(args.output.resolve())
    print(f'{args.output.resolve()} ({count} files)')


if __name__ == '__main__':
    main()
