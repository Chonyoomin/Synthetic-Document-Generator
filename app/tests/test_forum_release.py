import hashlib,json
from datetime import datetime,timedelta
from pathlib import Path

import pytest

from forum_helpers import ForumBackend,forum_request
from quora_helpers import QuoraBackend,quora_request
from yahoo_answers_helpers import YahooAnswersBackend,yahoo_answers_request
from yahoo_news_helpers import YahooNewsBackend,yahoo_news_request
from synthdoc.config import Settings,load_request
from synthdoc.new_workflow import ArtifactWorkflow
from test_contracts import settings_data


FAMILIES=[('generic_forum',ForumBackend,forum_request),('quora',QuoraBackend,quora_request),('yahoo_answers',YahooAnswersBackend,yahoo_answers_request),('yahoo_news_comments',YahooNewsBackend,yahoo_news_request)]


def advancing_backend(factory,platform):
    backend=factory()
    invoke=backend.invoke
    def wrapped(spec,effort,schema,messages,output_tokens):
        result=invoke(spec,effort,schema,messages,output_tokens)
        if schema.__name__=='Content':
            payload=json.loads(messages[-1]['content'])
            index=payload.get('artifact_index',1)
            if index>1 and platform!='generic_forum':
                delta=timedelta(minutes=3*(index-1))
                for row in result.data['messages']:
                    row['timestamp']=(datetime.fromisoformat(row['timestamp'])+delta).isoformat()
                first,reply,last=result.data['messages']
                first['text']='Put a short directory beside the entrance. Repeat the topic names on shelf labels so visitors can find folders quickly.'
                reply['text']='That arrangement sounds practical. I can prepare the directory and labels before Thursday.'
                last['text']='Leave a wide path beside the table and keep frequently used folders on the middle shelf.'
        return result
    backend.invoke=wrapped
    return backend


@pytest.mark.parametrize('platform,factory,request_factory',FAMILIES)
def test_all_forum_designs_preserve_connected_and_revised_identity_site_and_old_bytes(tmp_path,platform,factory,request_factory):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.limits.word_tolerance=10
    backend=advancing_backend(factory,platform)
    runner=ArtifactWorkflow(settings,backend)
    request=request_factory(quantity=2)
    request['prompt']+=' Keep these connected with the same people.'
    results=runner.run_batch(request,seed=41,require_human_review=True)
    assert len(results)==2
    assert all(result['status']=='pending_human_review' for result in results),[(r['status'],r.get('error'),r.get('findings')) for r in results]
    first,last=results
    assert first['identities']==last['identities']
    assert first['web_address']==last['web_address']
    assert first['content']['forum']['site_name']==last['content']['forum']['site_name']
    assert first['content']['messages'][-1]['timestamp']<last['content']['messages'][0]['timestamp']
    assert first['content']['messages'][0]['text']!=last['content']['messages'][0]['text']
    paths=[Path(item['ground_truth_path']) for item in results]+[Path(a['path']) for item in results for a in item['artifacts']]
    before={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    revised=runner.revise_artifact(last['job_id'],last['artifact_id'],'Use a calmer tone.')
    assert revised['status']=='pending_human_review',revised.get('error') or revised.get('findings')
    assert revised['identities']==last['identities']
    assert revised['web_address']==last['web_address']
    assert revised['time_presentation']==last['time_presentation']
    assert revised['artifact_id']!=last['artifact_id']
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest()==value for path,value in before.items())
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('name,platform,surface',[
    ('forum-generic.yaml','generic_forum','desktop_web'),('forum-quora.yaml','quora','desktop_web'),
    ('forum-yahoo-answers.yaml','yahoo_answers','desktop_web'),('forum-yahoo-news.yaml','yahoo_news_comments','desktop_web'),
    ('forum-phone.yaml','generic_forum','mobile')])
def test_forum_operator_requests_select_documented_routes(name,platform,surface):
    request=load_request(Path(__file__).parents[1]/'examples'/name)
    assert request.category=='forum'
    assert request.platform==platform
    assert request.visual_parameters.surface==surface
    assert request.output_formats==['png']
    if surface=='mobile':
        assert request.request_version==2 and request.visual_parameters.device_profile=='iphone_island'
    if platform=='yahoo_answers':
        assert request.captured_at.startswith('2018')
