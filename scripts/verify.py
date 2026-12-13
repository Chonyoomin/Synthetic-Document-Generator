import subprocess
import sys
from pathlib import Path


stage = sys.argv[1]
command = [sys.executable,'-m','pytest','-q']
result = subprocess.run(command,text=True,capture_output=True)
text = 'Command: ' + ' '.join(command) + '\n' + result.stdout + result.stderr
directory = Path('memory/evidence')
directory.mkdir(parents=True,exist_ok=True)
(directory/f'{stage}-tests.txt').write_text(text)
Path('memory/execution_evidence.txt').write_text(text)
print(text)
raise SystemExit(result.returncode)
