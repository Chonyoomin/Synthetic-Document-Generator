import pytest

from synthdoc.storage import Store


def test_restart_preserves_provenance_issues_and_atomic_budget(tmp_path):
    path = tmp_path/'system.sqlite'
    store = Store(path)
    run = store.create_run({'topic':'fiction'}, {'budget':100})
    version = store.create_version(run['id'])
    store.update_version(version['document_id'], 1, issues=['Repair ending'], phase='generated')
    store.event('call',run['id'],model='writer',effort='low',usage=None)
    store.charge(run['id'],70,100)
    with pytest.raises(ValueError, match='budget'):
        store.charge(run['id'],31,100)
    store.close()
    restored = Store(path)
    assert restored.run(run['id'])['spent'] == 70
    assert restored.versions(run['id'])[0]['issues'] == ['Repair ending']
    assert restored.events(run['id'],'call')[0]['effort'] == 'low'
    restored.refund(run['id'],20)
    assert restored.run(run['id'])['spent'] == 50
    second = restored.create_version(run['id'],version['document_id'],1,'Fix ending')
    assert second['version'] == 2
    assert second['parent_version'] == 1
    restored.close()


def test_structured_records_survive_restart_with_synthetic_provenance(tmp_path):
    path=tmp_path/'system.sqlite'
    store=Store(path)
    run=store.create_run({'category':'medical'},{'budget':100})
    identity=store.save_record('identities',run['id'],{'synthetic':True,'identity_id':'PERSON_000001','name':'Test Person'})
    artifact=store.save_record('artifacts',run['id'],{'synthetic':True,'category':'medical','format':'pdf','ground_truth_id':'GT_1'})
    store.save_record('ground_truth',run['id'],{'synthetic':True,'artifact_id':artifact['id'],'identity_ids':[identity['id']]})
    store.save_record('token_usage',run['id'],{'model':'codex:test','input_tokens':2,'output_tokens':3})
    with pytest.raises(ValueError,match='Synthetic provenance'):
        store.save_record('artifacts',run['id'],{'category':'medical'})
    with pytest.raises(ValueError,match='Unknown record table'):
        store.save_record('unlisted',run['id'],{})
    store.close()
    restored=Store(path)
    assert restored.record('identities',identity['id'])['identity_id']=='PERSON_000001'
    assert restored.records('ground_truth',run['id'])[0]['artifact_id']==artifact['id']
    assert restored.records('token_usage',run['id'])[0]['output_tokens']==3
    assert restored.db.execute('SELECT count(*) FROM jobs').fetchone()[0]==1
    restored.close()
