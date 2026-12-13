import json

import pytest
from pydantic import ValidationError

from synthdoc.config import Settings, load_request, public_data, read_yaml
from synthdoc.contracts import CATEGORY_SCHEMAS, Content, GENERATION_SCOPES, Request, parse_category_request, validate_category_content
from synthdoc.fixtures import generate_identity


def settings_data(tmp_path):
    choice = {'model':'small','effort':'low'}
    policy = {'normal':choice,'escalated':{'model':'large','effort':'medium'}}
    return dict(data_dir=str(tmp_path/'data'),accepted_dir=str(tmp_path/'accepted'),
                models={'small':{'model':'openai:configured-small','efforts':['low']},
                        'large':{'model':'openai:configured-large','efforts':['medium']}},
                profiles={'balanced':dict.fromkeys(['planner','generator','reviewer'],policy)})


@pytest.mark.parametrize('data',[{}, {'prompt':'  '},{'topic':'x','quantity':0},{'topic':'x','quantity':True},{'topic':'x','extra':'bad'}])
def test_bad_requests(data):
    with pytest.raises(ValidationError):
        Request.model_validate(data)


def test_yaml_validation_and_config_capabilities(tmp_path):
    path=tmp_path/'request.yaml'
    path.write_text('topic: Fictional story\nquantity: 2\n')
    request=load_request(path=path)
    settings=Settings.model_validate(settings_data(tmp_path))
    assert settings.check_request(request).quantity==2
    assert load_request(prompt='Fictional story').topic==''
    with pytest.raises(ValueError,match='exactly one'):
        load_request(path=path,prompt='other')
    path.write_text('topic: first\ntopic: second')
    with pytest.raises(ValueError,match='Duplicate'):
        read_yaml(path)
    data=settings_data(tmp_path)
    data['models']['small']['efforts']=[]
    with pytest.raises(ValueError,match='unsupported effort'):
        Settings.model_validate(data)


def test_secret_configuration_is_rejected_and_snapshots_redacted(tmp_path,monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','a-private-test-value')
    assert 'a-private-test-value' not in json.dumps(public_data({'error':'a-private-test-value'}))
    data=settings_data(tmp_path)
    data['models']['small']['api_key']='a-private-test-value'
    with pytest.raises(ValueError):
        Settings.model_validate(data)
    monkeypatch.setenv('OTHER_API_KEY','a-quoted-"secret\\value')
    assert public_data({'nested':['a-quoted-"secret\\value']})=={'nested':['[REDACTED]']}


def test_limits_and_paths(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.prepare()
    with pytest.raises(ValueError,match='quantity'):
        settings.check_request(Request(topic='fiction',quantity=11))
    with pytest.raises(ValueError,match='Unknown'):
        settings.check_request(Request(topic='fiction',layout='missing'))


def test_custom_accepted_folder_is_not_restricted_to_one_name(tmp_path):
    data=settings_data(tmp_path)
    data['accepted_dir']=str(tmp_path/'data'/'approved')
    Settings.model_validate(data).prepare()
    data['accepted_dir']=str(tmp_path/'data'/'drafts')
    with pytest.raises(ValueError,match='overlap'):
        Settings.model_validate(data).prepare()


def test_unsupported_length_is_rejected_before_generation(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    with pytest.raises(ValueError,match='output capacity'):
        settings.check_request(Request(topic='fiction',target_words=2000))


def test_category_requests_cover_generation_scopes_and_severity(tmp_path):
    assert set(CATEGORY_SCHEMAS)==set(GENERATION_SCOPES)
    path=tmp_path/'request.yaml'
    path.write_text('category: legal\nartifact_type: police_report\nscenario: Fictional safety test\nseverity: egregious\nsafety_test_purpose: model attenuation\noutput_formats: [pdf]\n')
    request=load_request(path=path)
    assert request.category=='legal'
    assert request.severity=='egregious'
    assert request.synthetic_only is True
    assert type(request).__name__=='LegalRequest'
    assert parse_category_request({'category':'messaging','platform':'discord','scenario':'Fictional exchange'}).output_formats==['png']
    assert parse_category_request({'category':'medical','artifact_type':'clinical_note','scenario':'Fictional visit'}).output_formats==['pdf']
    with pytest.raises(ValidationError):
        parse_category_request({**request.model_dump(),'artifact_type':'birth_certificate'})
    with pytest.raises(ValidationError):
        parse_category_request({**request.model_dump(),'safety_test_purpose':''})
    with pytest.raises(ValidationError):
        parse_category_request({**request.model_dump(),'synthetic_only':False})


def test_synthetic_identity_is_repeatable_and_nonfunctional():
    first=generate_identity(12,seed=9)
    second=generate_identity(12,seed=9)
    assert first==second
    assert first.identity_id=='PERSON_000012'
    assert first.email.endswith('@example.com')
    assert first.synthetic is True and first.provenance=='faker'
    assert generate_identity(12,seed=9,job_id='job-a').identity_id != generate_identity(12,seed=9,job_id='job-b').identity_id
    assert generate_identity(12,seed=9,job_id='job-a') == generate_identity(12,seed=9,job_id='job-a')


def test_live_settings_require_codex_as_sole_model(tmp_path):
    data=settings_data(tmp_path)
    settings=Settings.model_validate(data)
    with pytest.raises(ValueError,match='sole supported live LLM'):
        settings.require_codex_only()
    for spec in data['models'].values():
        spec['model']=spec['model'].replace('openai:','codex:')
    assert Settings.model_validate(data).require_codex_only()


def test_structured_content_can_use_messages_or_fields():
    conversation=Content(title='Fictional chat',messages=[{'sender':'PERSON_000001','text':'Hello','timestamp':'2026-01-01T00:00:00Z'}])
    record=Content(title='Fictional record',fields=[{'label':'Patient ID','value':'PERSON_000001'}])
    assert conversation.messages[0].sender=='PERSON_000001'
    assert record.fields[0].value=='PERSON_000001'
    with pytest.raises(ValidationError):
        Content(title='Empty')


def test_category_content_requires_structured_fields_and_identity_linkage():
    identity=generate_identity(1,job_id='job-med')
    request=parse_category_request({'category':'medical','artifact_type':'patient_record','scenario':'Fictional visit'})
    data={'title':'Fictional note','fields':[
        {'label':'Patient ID','value':identity.identity_id},
        {'label':'Date','value':'2026-01-01'},
        {'label':'Summary','value':'Invented visit'}]}
    assert validate_category_content(request,data,[identity]).fields[0].value==identity.identity_id
    with pytest.raises(ValueError,match='synthetic identity'):
        validate_category_content(request,{**data,'fields':[{**data['fields'][0],'value':'PERSON_999999'},*data['fields'][1:]]},[identity])
    invoice=parse_category_request({'category':'financial','artifact_type':'invoice','scenario':'Fictional purchase'})
    details={'title':'Invoice','fields':[{'label':'Transaction ID','value':'TX_1'},
        {'label':'Date','value':'2026-01-01'},{'label':'Amount','value':'12.00'}]}
    with pytest.raises(ValueError,match='line items'):
        validate_category_content(invoice,details,[identity])
    details['line_items']=[{'description':'Widget','quantity':2,'unit_price':6.0,'total':12.0}]
    assert len(validate_category_content(invoice,details,[identity]).line_items)==1


def test_related_documents_reuse_identity_without_cross_job_collisions():
    left=generate_identity(1,seed=11,job_id='job-left',identity_group='case-7',reuse_identities=True)
    right=generate_identity(1,seed=22,job_id='job-right',identity_group='case-7',reuse_identities=True)
    unrelated=generate_identity(1,seed=11,job_id='job-third')
    assert left==right
    assert unrelated.identity_id!=left.identity_id
    assert generate_identity(2,identity_group='case-7',reuse_identities=True).identity_id!=left.identity_id
    with pytest.raises(ValueError,match='identity group'):
        generate_identity(1,reuse_identities=True)


def test_request_grouping_and_language_are_validated():
    request=Request(topic='Fictional sequence',identity_group='case-7',reuse_identities=True,
                    scenario_group='series-2',scenario_part=2,language='zh-Hant-TW')
    assert request.scenario_part==2
    with pytest.raises(ValidationError,match='Identity reuse'):
        Request(topic='Fictional sequence',reuse_identities=True)
    with pytest.raises(ValidationError,match='Scenario part'):
        Request(topic='Fictional sequence',scenario_part=2)
    with pytest.raises(ValidationError):
        Request(topic='Fictional sequence',language='en_US')
