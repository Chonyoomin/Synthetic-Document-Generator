import re
from pathlib import Path

import pytest
import yaml

from synthdoc.activity import materialize_activity_request, plan_activity
from synthdoc.contracts import Request
from synthdoc.config import Settings
from synthdoc.intent_agent import IntentAgent
from helpers import FakeBackend
from test_contracts import settings_data


ROOT=Path(__file__).resolve().parents[2]


def test_documented_structured_activity_request_replays_exact_targets():
    section=(ROOT/'app/CONFIGURATION.md').read_text().split('## Activity density',1)[1].split('## AI chatbot conversations',1)[0]
    source=re.search(r'```yaml\n(.*?)```',section,re.S).group(1)
    request=Request.model_validate(yaml.safe_load(source))
    first=plan_activity(request,'JOB_OPERATOR',1,42)
    restored=Request.model_validate(request.model_dump())
    assert plan_activity(restored,'JOB_OPERATOR',1,42,saved=first)==first
    assert first['targets']=={'thread_entries':5,'replies':2}
    assert request.visual_parameters.surface=='desktop_web' and request.quantity==1


@pytest.mark.parametrize('phrase,key,count,replies',[
    ('with quiet activity; show 6 inbox rows','inbox_rows',6,None),
    ('with busy activity; show 6 adjacent conversations','adjacent_conversations',6,None),
    ('with 5 comments and 2 replies','thread_entries',5,2),
    ('with 5 comments, including 2 replies','thread_entries',5,2),
])
def test_documented_prompt_counts_match_structured_activity(tmp_path,phrase,key,count,replies):
    category,platform={'inbox_rows':('email','gmail'),'adjacent_conversations':('messaging','slack'),'thread_entries':('social_media','reddit')}[key]
    values=dict(category=category,platform=platform,prompt='Create a desktop screenshot '+phrase,visual_parameters={'surface':'desktop_app' if platform=='slack' else 'desktop_web'})
    backend=FakeBackend()
    backend.responses['IntentSlots'].append({k:v for k,v in values.items() if k!='prompt'})
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(values['prompt'])
    request=Request.model_validate(planned['request'])
    assert backend.calls[0]['schema']=='IntentSlots'
    direct=Request.model_validate(materialize_activity_request(values))
    targets={key:count}
    if replies is not None:targets['replies']=replies
    structured=Request(**dict(values,prompt='Create an invented discussion.',activity_level=request.activity_level,activity_counts={k:{'minimum':v,'maximum':v} for k,v in targets.items()}))
    assert plan_activity(request,'JOB_OPERATOR',1,42)['targets']==targets
    assert plan_activity(structured,'JOB_OPERATOR',1,42)['targets']==targets
    assert plan_activity(direct,'JOB_OPERATOR',1,42)['targets']==targets
    if platform=='slack':assert request.message_count.minimum==request.message_count.maximum==8
