import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import parse_category_request
from synthdoc.intent_agent import IntentAgent
from test_contracts import settings_data


@pytest.mark.parametrize('extracted',[None,['png'],['html']])
@pytest.mark.parametrize('prompt,expected',[
    ('Create a desktop Reddit post. No downloadable HTML; use PNG.',['png']),
    ('Create a desktop Reddit post. No standalone HTML output.',['png']),
    ('Export a desktop Reddit post to HTML.',['html']),
    ('Save the desktop Reddit post to HTML.',['html']),
    ('Export a desktop Reddit post to HTML and PNG.',['html','png']),
    ('Save this Reddit post to PNG and HTML.',['png','html']),
    ('Create a desktop Reddit post. Export to HTML.',['html']),
    ('Create a desktop Reddit post with downloadable HTML.',['html']),
    ('Create a standalone HTML view of a Reddit post.',['html']),
    ('Create a desktop Reddit post. No scripts; export this post to HTML.',['html']),
    ('Create a desktop Reddit post. No standalone HTML for the old version; export this post to HTML.',['html']),
    ('Create a desktop Reddit post. No downloadable HTML for the old version, but export this post to HTML.',['html']),
    ('Create a desktop Reddit post. Do not export this post to HTML.',['png']),
    ('Create a desktop Reddit post whose body says "Export a desktop Reddit post to HTML".',['png']),
    ('Create a desktop Reddit post whose body says `Save this post to HTML`.',['png']),
    ('Create a desktop Reddit post about how to export this post to HTML.',['png']),
    ('Create a desktop Reddit post whose body says export this post to HTML.',['png']),
])
def test_documented_html_intent_repairs_preserve_scope_and_order(tmp_path,prompt,expected,extracted):
    backend=FakeBackend()
    values=dict(category='social_media',platform='reddit',visual_parameters={'surface':'desktop_web'})
    if extracted is not None:values['output_formats']=extracted
    backend.responses['IntentSlots'].append(values)
    result=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert result['route']==('html' if 'html' in expected else 'artifact')
    assert result['request']['category']=='social_media' and result['request']['platform']=='reddit'
    assert result['request']['visual_parameters']['surface']=='desktop_web'
    assert result['request']['output_formats']==expected
    assert result['request']['prompt']==prompt
    assert [call['schema'] for call in backend.calls]==['IntentSlots']
    structured=parse_category_request(dict(category='social_media',platform='reddit',prompt=prompt,
                                          output_formats=expected,visual_parameters={'surface':'desktop_web'}))
    assert structured.output_formats==result['request']['output_formats']
    assert not list(tmp_path.rglob('*.html')) and not list(tmp_path.rglob('*.png'))
