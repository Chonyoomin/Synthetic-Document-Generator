import os
import sys
from pathlib import Path


def main():
    selected = os.environ.get('SYNTHDOC_MCP_DATA_DIR')
    root = Path(selected).expanduser() if selected else Path.home() / '.local' / 'share' / 'synthdoc-mcp'
    executable = root / 'venv' / 'bin' / 'python'
    if not executable.is_file():
        sys.stderr.write('Synthetic Documents MCP setup is missing. Run python3 scripts/setup_mcp.py from the plugin root.\n')
        return 1
    os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', str(root / 'browsers'))
    os.execv(str(executable), [str(executable), '-m', 'synthdoc.mcp_server'])


if __name__ == '__main__':
    raise SystemExit(main())
