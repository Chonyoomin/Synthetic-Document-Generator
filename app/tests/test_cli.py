import json
from pathlib import Path

from synthdoc.__main__ import main


def invoke(capsys,*args):
    code=main(list(args))
    output=capsys.readouterr()
    return code,json.loads(output.out if code in (0,1) else output.err)


def test_revision_cli_accepts_typed_persona_controls():
    from synthdoc.__main__ import parser

    args=parser().parse_args(['revise-artifact','JOB_VOICE','ART_000001',
                              '--feedback','Change the sender voice',
                              '--speaker-profile','sender.archetype=relaxed',
                              '--speaker-profile','sender.burst_tendency=burst'])

    assert args.speaker_profile==['sender.archetype=relaxed','sender.burst_tendency=burst']


def test_revision_cli_accepts_generated_profile_picture():
    from synthdoc.__main__ import parser

    args=parser().parse_args(['revise-artifact','JOB_PHOTO','ART_000001',
                              '--feedback','Keep the messages and add a contact image',
                              '--generated-profile-picture'])
    assert args.generated_profile_picture is True


def test_cli_demo_inspect_approve_and_status(tmp_path,capsys):
    code,result=invoke(capsys,'demo','--data-dir',str(tmp_path/'demo'))
    assert code==0
    assert result['fixture'] is True
    doc=result['documents'][0]
    assert doc['status']=='pending_human_review'
    config=result['config_path']
    run_id=result['run']['id']
    code,pending=invoke(capsys,'--config',config,'review','list')
    assert code==0 and len(pending['documents'])==1
    code,inspected=invoke(capsys,'--config',config,'inspect',doc['document_id'],'--version','1')
    assert code==0 and Path(inspected['pdf_path']).is_file()
    code,accepted=invoke(capsys,'--config',config,'accept',doc['document_id'],'--version','1')
    assert code==0 and accepted['status']=='accepted'
    code,status=invoke(capsys,'--config',config,'status',run_id)
    assert status['run']['counts']=={'accepted':1}
    assert status['run']['usage_summary']['reported_tokens']==0
    assert len(status['run']['usage_summary']['model_effort_counts'])==3


def test_cli_generate_yaml_revision_and_rejection(tmp_path,capsys):
    _,demo=invoke(capsys,'demo','--data-dir',str(tmp_path/'demo'))
    config=demo['config_path']
    request=tmp_path/'request.yaml'
    request.write_text('topic: Fictional archive meeting\ntarget_words: 80\nlayout: document\nquantity: 2\n')
    code,result=invoke(capsys,'--config',config,'generate','--request',str(request))
    assert code==0 and len(result['documents'])==2
    doc=result['documents'][0]
    code,revised=invoke(capsys,'--config',config,'revise',doc['document_id'],'--version','1','--feedback','Improve the ending')
    assert code==0 and revised['documents'][0]['version']==2
    code,rejected=invoke(capsys,'--config',config,'reject',doc['document_id'],'--version','2')
    assert code==0 and rejected['status']=='rejected'
    code,resumed=invoke(capsys,'--config',config,'resume',result['run']['id'])
    assert code==0


def test_cli_validation_never_echoes_inline_keys(tmp_path,capsys):
    config=tmp_path/'bad.yaml'
    config.write_text('api_key: a-key-that-must-not-be-echoed\n')
    code,result=invoke(capsys,'--config',str(config),'generate','--prompt','fiction')
    assert code==2
    assert 'a-key-that-must-not-be-echoed' not in json.dumps(result)


def test_cli_requires_a_nonempty_request(tmp_path,capsys):
    code,result=invoke(capsys,'generate','--prompt',' ')
    assert code==2 and result['error']=='Provide a nonempty generation request'


def test_normal_generation_defaults_to_codex_and_remains_pending(tmp_path,capsys,monkeypatch):
    import synthdoc.__main__ as cli
    from synthdoc.codex_backend import CodexBackend
    from synthdoc.config import load_settings
    from helpers import FakeBackend
    from synthdoc.pdf import digest

    monkeypatch.delenv('SYNTHDOC_CONFIG',raising=False)
    default=cli.parser().parse_args(['generate','--prompt','Fiction']).config
    settings=load_settings(default)
    assert all(s.model.startswith('codex:') for s in settings.models.values())
    settings.data_dir=str(tmp_path/'data')
    settings.accepted_dir=str(tmp_path/'accepted')
    settings.output_dir=str(tmp_path/'output')
    settings.native_library_dir=str(Path('.runtime/pdf/lib').resolve())
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    backend=FakeBackend()
    calls=[]
    def invoke_codex(self,spec,effort,schema,messages,output_tokens):
        calls.append((spec.model,effort,schema.__name__))
        return backend.invoke(spec,effort,schema,messages,output_tokens)
    monkeypatch.setattr(CodexBackend,'invoke',invoke_codex)
    request=tmp_path/'request.yaml'
    request.write_text('topic: A fictional archive discovery\ntarget_words: 100\n')
    code,result=invoke(capsys,'generate','--request',str(request))
    assert code==0
    assert calls==[('codex:gpt-6-luna','low','Plan'),('codex:gpt-6-sol','medium','Content'),('codex:gpt-6-sol','medium','QualityReport')]
    version=result['documents'][0]
    assert version['status']=='pending_human_review'
    assert list(Path(settings.accepted_dir).iterdir())==[]
    assert list(Path(settings.output_dir).iterdir())==[]
    code,accepted=invoke(capsys,'accept',version['document_id'],'--version','1')
    assert code==0 and accepted['status']=='accepted'
    assert digest(accepted['decision']['accepted_path'])==version['pdf_hash']
    assert Path(accepted['output_path']).parent==Path(settings.output_dir)
    assert digest(accepted['output_path'])==version['pdf_hash']


def test_codex_failure_never_produces_a_fixture_pdf(tmp_path,capsys,monkeypatch):
    import synthdoc.__main__ as cli
    from synthdoc.codex_backend import CodexBackend
    from synthdoc.config import load_settings

    monkeypatch.delenv('SYNTHDOC_CONFIG',raising=False)
    settings=load_settings(cli.parser().parse_args(['generate','--prompt','Fiction']).config)
    settings.data_dir=str(tmp_path/'data')
    settings.accepted_dir=str(tmp_path/'accepted')
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    def missing(*args,**kwargs):
        raise ValueError('Codex CLI was not found')
    monkeypatch.setattr(CodexBackend,'invoke',missing)
    code,result=invoke(capsys,'generate','--prompt','Write a fictional narrative')
    assert code==1
    assert result['status']=='incomplete'
    assert result['stage']=='intent'
    assert 'Codex CLI was not found' in result['error']
    assert not list(Path(settings.data_dir).rglob('*.pdf'))
    assert not Path(settings.accepted_dir).exists()
