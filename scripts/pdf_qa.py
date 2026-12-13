import json
import sys
from pathlib import Path

sys.path[:0]=['app','app/tests']

from helpers import FakeBackend
from test_contracts import settings_data
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine


root=Path('tmp/pdfqa').resolve()
root.mkdir(parents=True,exist_ok=True)
results=[]
for layout,words in [('narrative',80),('narrative',2000),('document',1000)]:
    case=root/f'{layout}-{words}'
    data=settings_data(case)
    data['native_library_dir']=str(Path('.runtime/pdf/lib').resolve())
    data['models']['large']['output_tokens']=16000
    engine=Engine(Settings.model_validate(data),FakeBackend())
    run_id=engine.submit(Request(topic='Fictional visual layout fixture',target_words=words,layout=layout))
    result=engine.execute(run_id)
    results.append(result)
    print(layout,words,result['documents'][0]['status'],result['documents'][0].get('pdf_path'),result['documents'][0]['issues'])
    engine.store.close()
(root/'results.json').write_text(json.dumps(results,indent=2))
