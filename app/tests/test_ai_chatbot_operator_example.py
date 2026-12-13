from pathlib import Path

from synthdoc.config import load_request
from synthdoc.contracts import parse_category_request
from synthdoc.rendering import TemplateRegistry


def test_documented_assistant_request_loads_with_actual_defaults_and_roundtrips():
    path=Path(__file__).parents[1]/'examples'/'ai-chatbot.yaml'
    request=load_request(path)
    assert request.category=='messaging' and request.platform=='ai_chatbot'
    assert request.output_formats==['png']
    assert request.visual_parameters.surface=='desktop_app'
    assert (request.visual_parameters.width,request.visual_parameters.height)==(1440,900)
    assert request.message_count.minimum==request.message_count.maximum==8
    assert request.assistant_persona.display_name=='Orin'
    assert request.assistant_persona.voice_guidance=="Patient, concise explanations that answer the user's question."
    assert parse_category_request(request.model_dump())==request
    spec=TemplateRegistry().resolve(request.category,request.platform,request.visual_parameters.surface)
    assert spec.html_file=='desktop_ai_chatbot.html' and spec.supported_formats==('png','html')


def test_assistant_semantic_review_is_mandatory_with_zero_global_sample_rate(tmp_path):
    from helpers import report
    from test_ai_chatbot_roles import AssistantBackend,request_for,workflow_at
    backend=AssistantBackend()
    failed=report()
    failed['criteria'][0].update(passed=False,evidence='Reply ignores the preceding question',issue='Address the user question in the saved assistant voice')
    backend.responses['QualityReport'].append(failed)
    workflow,captured=workflow_at(tmp_path,backend)
    workflow.settings.evaluation.semantic_sample_rate=0
    result=workflow.run(request_for(),require_human_review=True)
    assert any(call['schema']=='QualityReport' for call in backend.calls)
    assert result['status']=='quarantined' and not captured
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
