import hashlib,json
from pathlib import Path

import pytest

from helpers import FakeBackend
from forum_helpers import ForumBackend,forum_request
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.package_selection import connected_output_instruction
from synthdoc.packages import artifact_member,source_file
from synthdoc.storage import Store
from test_contracts import settings_data


@pytest.mark.parametrize('prompt,expected',[
 ('Create two connected documents about the reading room.',True),
 ('Create two documents that are connected.',True),
 ('Create three connected PDFs.',True),
 ('Create two connected phone screenshots.',True),
 ('Create three related records from one invented case.',True),
 ('Generate two screenshots. Keep them connected.',True),
 ('Create two records sharing one invented scenario.',True),
 ('Create two documents.',False),
 ('Write two documents about connected records.',False),
 ('Create two documents. Body: "Keep them connected."',False),
 ('Write a document discussing connected outputs.',False),
 ('Create two unrelated documents.',False)])
def test_connection_requires_output_relationship(prompt,expected):
    assert connected_output_instruction(prompt) is expected


def test_typed_precedence_quantity_and_legacy_serialization():
    assert 'package_connected' not in Request(quantity=2,topic='Archive').model_dump()
    assert Request(quantity=2,prompt='Create two connected records.',package_connected=False).package_connected is False
    with pytest.raises(ValueError,match='greater than one'):
        Request(topic='Archive',package_connected=True)
    with pytest.raises(ValueError):
        Request(topic='Archive',quantity=2,package_connected='yes')


@pytest.mark.parametrize('connected',[True,False])
def test_intent_precedes_pdf_generation_and_exact_package_membership(tmp_path,connected):
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document',quantity=2,target_words=80,layout='document',package_connected=not connected))
    prompt='Create two connected documents about the reading room.' if connected else 'Create two documents about connected records.'
    planned=IntentAgent(settings,backend).plan(prompt)
    assert backend.calls[0]['schema']=='IntentSlots'
    assert planned['request']['package_connected'] is connected
    engine=Engine(settings,backend)
    run=engine.submit(Request.model_validate(planned['request']))
    result=engine.execute(run)
    assert all(item['status']=='pending_human_review' for item in result['documents'])
    assert ('package' in result) is connected
    if connected:
        package=result['package']
        assert package['status']=='pending_human_review'
        assert len(package['fingerprint'])==64
        assert package['preview_paths']==[file['path'] for member in package['members'] for file in member['files']]
        assert package['output_path'] is None
        assert [m['document_id'] for m in package['members']]==[v['document_id'] for v in result['documents']]
        assert result['documents'][0]['identity']==result['documents'][1]['identity']
        generated=[call['payload'] for call in backend.calls if call['schema']=='Content']
        assert generated[1]['series_history']==[result['documents'][0]['content']]
        for member in package['members']:
            assert member['review_state']=='pending' and len(member['files'])==1
            file=member['files'][0]
            assert hashlib.sha256(Path(file['path']).read_bytes()).hexdigest()==file['sha256']
        reopened=Engine(settings,backend)
        assert reopened.status(run)['package']==package
        assert engine.execute(run)['package']==package
    assert not list(Path(settings.accepted_dir).rglob('*.pdf'))


@pytest.mark.parametrize('group,part',[('',None),('CASE_PACKAGE',None),('CASE_PACKAGE',1)])
def test_structured_connected_forum_preserves_order_and_cached_package(tmp_path,group,part):
    settings=Settings.model_validate(settings_data(tmp_path))
    workflow=ArtifactWorkflow(settings,ForumBackend())
    values=forum_request(quantity=2,package_connected=True,job_id='JOB_PACKAGE_FORUM',scenario_group=group,scenario_part=part)
    results=workflow.run_batch(values)
    assert all(item['status']=='pending_human_review' for item in results),[(item['status'],item.get('error')) for item in results]
    package=results[0]['package']
    assert package==results[1]['package'] and package['status']=='pending_human_review'
    assert len(package['fingerprint'])==64
    assert package['preview_paths']==[file['path'] for member in package['members'] for file in member['files']]
    assert package['output_path'] is None
    assert [m['artifact_id'] for m in package['members']]==['ART_000001','ART_000002']
    assert results[0]['identities']==results[1]['identities']
    assert results[0]['scenario']==results[1]['scenario']
    assert all(item['request']['scenario_group']==group and item['request']['scenario_part']==part for item in results)
    assert results[0]['content']['messages'][-1]['timestamp']<results[1]['content']['messages'][0]['timestamp']
    before={item['ground_truth_path']:Path(item['ground_truth_path']).read_bytes() for item in results}
    assert workflow.run_batch(values)[0]['package']==package
    assert all(Path(path).read_bytes()==raw for path,raw in before.items())
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
    other=dict(results[0],job_id='JOB_WRONG')
    with pytest.raises(ValueError,match='different job'):
        artifact_member(other,results[0]['job_id'],Path(results[0]['ground_truth_path']).parent,package['package_id'])
    store=Store(workflow._database_path())
    with pytest.raises(ValueError,match='reserved owner order'):
        store.update_package_members(package['package_id'],list(reversed(package['members'])))
    store.close()


def test_failed_pdf_package_remains_incomplete_with_all_reserved_slots(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Archive note',paragraphs=[],refusal='Unable to comply'))
    engine=Engine(settings,backend,renderer=False)
    run=engine.submit(Request(topic='Archive',quantity=2,package_connected=True,target_words=80))
    result=engine.execute(run)
    assert result['package']['status']=='incomplete'
    assert len(result['package']['members'])==2
    assert result['package']['members'][0]['generation_status']=='failed'
    assert result['package']['members'][1]['generation_status']=='queued'
    assert not result['package']['members'][0]['files']


def test_package_file_rejects_unsafe_missing_and_changed_paths(tmp_path):
    root=tmp_path/'owner';root.mkdir()
    path=root/'item.json';path.write_bytes(b'{}')
    expected=hashlib.sha256(path.read_bytes()).hexdigest()
    assert source_file(str(path),expected,root,'json')['sha256']==expected
    link=root/'link.pdf';link.symlink_to(path)
    for candidate,owner,digest in [(link,root,expected),(path,tmp_path/'other',expected),(path,root,'0'*64),(root/'missing.pdf',root,expected)]:
        with pytest.raises(ValueError):
            source_file(str(candidate),digest,owner,'json')


@pytest.mark.parametrize('count',[12,21])
def test_connected_phone_capture_set_is_one_member_with_every_page(tmp_path,count):
    from datetime import datetime,timedelta
    from m3_phone_helpers import NativeChatBackend,phone_values
    from synthdoc.phone_review import validate_capture_set
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.limits.word_tolerance=1
    backend=NativeChatBackend()
    invoke=backend.invoke
    def next_content(spec,effort,schema,messages,output_tokens):
        result=invoke(spec,effort,schema,messages,output_tokens)
        if schema.__name__=='Content':
            payload=json.loads(messages[-1]['content'])
            if payload['artifact_index']>1:
                for row in result.data['messages']:
                    row['text']='Later, '+row['text'][0].lower()+row['text'][1:]
                    row['timestamp']=(datetime.fromisoformat(row['timestamp'])+timedelta(minutes=30)).isoformat()
        return result
    backend.invoke=next_content
    workflow=ArtifactWorkflow(settings,backend)
    request=phone_values(count,profile='android_gesture',quantity=2,package_connected=True,job_id='JOB_PACKAGE_PHONE',captured_at='2026-11-30T19:00:00+00:00')
    results=workflow.run_batch(request)
    if count>20:
        assert len(results)==1 and results[0]['status']=='confirmation_required'
        assert not backend.calls
        results=workflow.confirm_count(results[0]['confirmation_id'],results[0]['fingerprint'])
    assert len(results)==2 and all(item['status']=='pending_human_review' for item in results),[(r['status'],r.get('error'),r.get('findings')) for r in results]
    package=results[0]['package']
    assert len(package['members'])==2 and package['status']=='pending_human_review'
    for result,member in zip(results,package['members']):
        manifest=validate_capture_set(result)
        assert manifest['capture_count']>1
        assert member['capture_manifest']['sha256']==result['capture_manifest']['sha256']
        assert len(member['files'])==len(result['artifacts'])
        assert [file['sha256'] for file in member['files']]==[file['sha256'] for file in result['artifacts']]
        assert member['capture_manifest']['role']=='internal'
    assert results[0]['identities']==results[1]['identities']
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


def test_explicit_false_keeps_structured_batch_independent_and_single_unchanged(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    engine=Engine(settings,FakeBackend(),renderer=False)
    for quantity in (1,2):
        run=engine.submit(Request(topic='Archive',quantity=quantity,package_connected=False,prompt='Create two connected records.',target_words=80))
        result=engine.execute(run)
        assert 'package' not in result and len(result['documents'])==quantity
    assert engine.store.db.execute('SELECT COUNT(*) FROM packages').fetchone()[0]==0


def test_package_store_rejects_duplicate_missing_order_cross_owner_and_changed_files(tmp_path):
    store=Store(tmp_path/'data.sqlite')
    request=dict(quantity=2,package_connected=True,job_id='JOB_PACKAGE')
    root=tmp_path/'generated'/'JOB_PACKAGE'
    root.mkdir(parents=True)
    slots=[dict(artifact_id=f'ART_{index:06d}',index=index) for index in (1,2)]
    with pytest.raises(ValueError,match='unique and ordered'):
        store.create_package('artifact_job','JOB_PACKAGE',request,[slots[0],slots[0]],root)
    with pytest.raises(ValueError,match='unique and ordered'):
        store.create_package('artifact_job','JOB_PACKAGE',request,[slots[0],dict(slots[0],index=2)],root)
    package=store.create_package('artifact_job','JOB_PACKAGE',request,slots,root)
    assert store.create_package('artifact_job','JOB_PACKAGE',request,slots,root)==package
    with pytest.raises(ValueError,match='different exact membership'):
        store.create_package('artifact_job','JOB_PACKAGE',dict(request,prompt='changed'),slots,root)
    incomplete=store.update_package_members(package['package_id'],[])
    assert incomplete['status']=='incomplete' and len(incomplete['members'])==2
    member=dict(slots[0],generation_status='pending_human_review',review_state='pending',files=[])
    with pytest.raises(ValueError,match='incomplete'):
        store.update_package_members(package['package_id'],[member])
    path=tmp_path/'file.png';path.write_bytes(b'pixels')
    member['files']=[dict(path=str(path),sha256='0'*64,format='png',role='capture')]
    with pytest.raises(ValueError):
        store.update_package_members(package['package_id'],[member])
    store.close()


def test_structured_pdf_package_matches_prompted_route_and_keeps_explicit_fields(tmp_path):
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    backend=FakeBackend()
    first='Luma Vey checked the reading room before the afternoon meeting. The green folders were arranged beside the window, and the shelf labels matched the directory. She left a clear space for visitors to place their notes and asked Eren Solm to check the spare envelopes.'
    second='Luma Vey returned after the meeting and found the folders in order. Eren Solm had checked the envelopes and placed the remaining notes in the cedar drawer. The room was ready for the next group, with the directory still visible beside the entrance.'
    backend.responses['Content'].extend([dict(title='Reading room preparation',paragraphs=[first]),dict(title='Reading room follow-up',paragraphs=[second])])
    settings.limits.word_tolerance=.3
    engine=Engine(settings,backend)
    request=Request(prompt='Two archive notes',quantity=2,package_connected=True,target_words=45,layout='document',tone='warm',faker={'locale':'en_US','seed':7})
    run=engine.submit(request)
    result=engine.execute(run)
    assert result['package']['status']=='pending_human_review',result['documents']
    assert result['package']['request']['tone']=='warm' and result['package']['request']['quantity']==2
    assert [member['index'] for member in result['package']['members']]==[1,2]
    from pypdf import PdfReader
    for version,text in zip(result['documents'],[first,second]):
        extracted=' '.join(page.extract_text() for page in PdfReader(version['pdf_path']).pages)
        assert text in ' '.join(extracted.split())
        assert result['package']['package_id'] not in extracted
        assert 'synthetic' not in extracted.lower()


def test_package_pdf_rejects_nonexistent_run_and_cross_version_source(tmp_path):
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    engine=Engine(settings,FakeBackend())
    run=engine.submit(Request(topic='Archive',quantity=2,package_connected=True,target_words=80))
    result=engine.execute(run)
    package=result['package']
    saved_package=engine.store.package(package['package_id'])
    with pytest.raises(ValueError,match='Unknown run'):
        engine.store.create_package('pdf_run','UNKNOWN_RUN',dict(quantity=2),package['slots'],Path(settings.data_dir)/'drafts')
    other=engine.submit(Request(topic='Another archive',target_words=80))
    foreign=engine.execute(other)['documents'][0]
    forged=json.loads(json.dumps(package['members']))
    forged[0]['files'][0].update(path=foreign['pdf_path'],sha256=foreign['pdf_hash'])
    with pytest.raises(ValueError,match='exact saved version'):
        engine.store.update_package_members(package['package_id'],forged)
    with pytest.raises(ValueError,match='different run'):
        engine.store.create_package('pdf_run',other,dict(quantity=2),package['slots'],Path(settings.data_dir)/'drafts')
    invalid=tmp_path/'invalid.pdf';invalid.write_bytes(b'not a PDF')
    with pytest.raises(ValueError,match='not valid pdf'):
        source_file(str(invalid),hashlib.sha256(invalid.read_bytes()).hexdigest(),tmp_path,'pdf')
    assert engine.store.package(package['package_id'])==saved_package


def test_single_prompt_relationship_word_does_not_create_multi_member_package(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document',quantity=1,package_connected=True))
    result=IntentAgent(settings,backend).plan('Create one connected document about an archive.')
    assert result['request']['package_connected'] is False
