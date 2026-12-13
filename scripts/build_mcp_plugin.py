import json
import shutil
import tempfile
from pathlib import Path


def clean(directory):
    for path in directory.rglob('*'):
        if path.is_file() and (path.suffix in {'.pyc', '.pyo'} or path.name in {'.DS_Store'}):
            path.unlink()
    for path in sorted(directory.rglob('__pycache__'), reverse=True):
        shutil.rmtree(path)


def main():
    project = Path(__file__).resolve().parents[1]
    manifest = json.loads((project / 'plugin.json').read_text(encoding='utf-8'))
    destination = project / 'dist' / f"{manifest['name']}-{manifest['version']}.zip"
    destination.parent.mkdir(exist_ok=True)
    if destination.exists():
        raise FileExistsError(f'Package already exists: {destination}')
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / manifest['name']
        root.mkdir()
        for name in ('plugin.json', 'mcp.json', 'pyproject.toml', 'README.md'):
            shutil.copy2(project / name, root / name)
        for name in ('app/synthdoc', 'src/synthetic_agents'):
            source = project / name
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        (root / 'scripts').mkdir()
        for name in ('start_mcp.py', 'setup_mcp.py'):
            shutil.copy2(project / 'scripts' / name, root / 'scripts' / name)
        (root / 'docs').mkdir()
        shutil.copy2(project / 'docs' / 'LOCAL_MCP_SERVER.md', root / 'docs' / 'LOCAL_MCP_SERVER.md')
        clean(root)
        shutil.make_archive(str(destination.with_suffix('')), 'zip', Path(temporary), manifest['name'])
    print(destination)


if __name__ == '__main__':
    main()
