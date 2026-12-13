import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--skip-browser', action='store_true')
    args = parser.parse_args()
    selected = os.environ.get('SYNTHDOC_MCP_DATA_DIR')
    root = Path(selected).expanduser() if selected else Path.home() / '.local' / 'share' / 'synthdoc-mcp'
    if any(path.is_symlink() for path in (root, *root.parents)):
        raise ValueError('MCP data root cannot contain symlinks')
    root.mkdir(parents=True, exist_ok=True)
    environment = root / 'venv'
    venv.create(environment, with_pip=True)
    python = environment / 'bin' / 'python'
    project = Path(__file__).resolve().parents[1]
    subprocess.run([str(python), '-m', 'pip', 'install', '--upgrade', str(project) + '[mcp]'], check=True)
    if not args.skip_browser:
        browser_environment = os.environ.copy()
        browser_environment['PLAYWRIGHT_BROWSERS_PATH'] = str(root / 'browsers')
        subprocess.run([str(python), '-m', 'playwright', 'install', 'chromium'], env=browser_environment, check=True)
    subprocess.run([str(python), '-c', 'from synthdoc.mcp_server import mcp; print(mcp.name)'], check=True)


if __name__ == '__main__':
    main()
