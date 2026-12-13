from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from synthdoc.contracts import Bounds, Request
from synthdoc.messaging_confirmation import ConfirmationLedger, confirmation_fingerprint, select_message_count
from synthdoc.personas import is_one_sided, plan_turns


def request(**updates):
    values=dict(category='messaging',prompt='Archive chat',message_count=dict(minimum=18,maximum=23))
    values.update(updates)
    return Request(**values)


def people(count=2):
    return [dict(identity_id=f'PERSON_{index:06d}',name=f'Archive Person {index}') for index in range(1,count+1)]


def test_preselection_matches_turn_plan_across_batch_and_saved_override():
    selected=[]
    item=request()
    for index in range(1,9):
        count=select_message_count(item,index,17,'JOB_COUNTS',one_sided=is_one_sided(item))
        plan=plan_turns(item,people(),{},index,17,'JOB_COUNTS')
        assert count==plan['bubble_count']
        assert plan_turns(item,people(),{},index,17,'JOB_COUNTS',selected_count=count)['bubble_count']==count
        selected.append(count)
    assert selected==[select_message_count(item,index,17,'JOB_COUNTS',one_sided=False) for index in range(1,9)]
    assert len(set(selected))>1 and all(18<=value<=23 for value in selected)


def test_preselection_respects_feasibility_one_sided_and_exact_bounds():
    item=request(participants=dict(minimum=3,maximum=3),message_count=dict(minimum=1,maximum=3))
    assert select_message_count(item,1,3,'JOB_THREE')==3
    assert select_message_count(item,1,3,'JOB_THREE',one_sided=True) in {1,2,3}
    impossible=item.model_copy(update={'message_count':Bounds(minimum=1,maximum=2)})
    with pytest.raises(ValueError,match='participants'):
        select_message_count(impossible)
    with pytest.raises(ValueError,match='Saved message count'):
        select_message_count(request(),selected_count=24)
    with pytest.raises(ValueError,match='Saved message count'):
        select_message_count(request(),selected_count=True)
    assert select_message_count(request(message_count=dict(minimum=20,maximum=20)))==20
    assert select_message_count(request(message_count=dict(minimum=21,maximum=21)))==21


def test_fingerprint_binds_request_count_order_seed_job_and_revision_identity():
    item=request().model_dump()
    same=dict(reversed(list(item.items())))
    first=confirmation_fingerprint(item,[20,21],17,'JOB_A')
    assert first==confirmation_fingerprint(same,[20,21],17,'JOB_A')
    variants=[(dict(item,tone='quiet'),[20,21],17,'JOB_A',''),
              (item,[21,20],17,'JOB_A',''),(item,[20,22],17,'JOB_A',''),
              (item,[20,21],18,'JOB_A',''),(item,[20,21],17,'JOB_B',''),
              (item,[20,21],17,'JOB_A','ART_000001')]
    assert all(first!=confirmation_fingerprint(*values) for values in variants)
    with pytest.raises(ValueError,match='positive selected counts'):
        confirmation_fingerprint(item,[20,0],17,'JOB_A')


def test_pending_confirmation_survives_restart_and_is_atomic_idempotent(tmp_path):
    path=tmp_path/'messaging-confirmations.sqlite'
    payload=request().model_dump()
    execution=dict(quantity=2,selected_counts=[20,21],artifact_indexes=[1,2])
    ledger=ConfirmationLedger(path)
    pending=ledger.create_pending(payload,[20,21],17,'JOB_A',execution)
    assert pending['status']=='confirmation_required' and pending['decision_at'] is None
    assert ledger.create_pending(payload,[20,21],17,'JOB_A',execution)==pending
    assert ledger.db.execute('SELECT COUNT(*) FROM confirmations').fetchone()[0]==1
    ledger.close()
    reopened=ConfirmationLedger(path)
    assert reopened.get(pending['confirmation_id'])==pending
    confirmed=reopened.confirm(pending['confirmation_id'],pending['fingerprint'])
    assert confirmed['status']=='confirmed' and confirmed['decision_at']
    assert reopened.confirm(pending['confirmation_id'],pending['fingerprint'])==confirmed
    assert reopened.create_pending(payload,[20,21],17,'JOB_A',execution)==confirmed
    with pytest.raises(ValueError,match='different decision'):
        reopened.cancel(pending['confirmation_id'],pending['fingerprint'])
    reopened.close()


def test_cancel_stale_and_changed_execution_cannot_generate_a_confirmation(tmp_path):
    ledger=ConfirmationLedger(tmp_path/'messaging-confirmations.sqlite')
    payload=request().model_dump()
    pending=ledger.create_pending(payload,[21],7,'JOB_B',dict(quantity=1,selected_counts=[21]))
    with pytest.raises(ValueError,match='stale or unrelated'):
        ledger.confirm(pending['confirmation_id'],'0'*64)
    with pytest.raises(ValueError,match='conflicts'):
        ledger.create_pending(payload,[21],7,'JOB_B',dict(quantity=1,selected_counts=[22]))
    assert ledger.get(pending['confirmation_id'])==pending
    canceled=ledger.cancel(pending['confirmation_id'],pending['fingerprint'])
    assert canceled['status']=='canceled' and canceled['decision_at']
    assert ledger.cancel(pending['confirmation_id'],pending['fingerprint'])==canceled
    with pytest.raises(ValueError,match='different decision'):
        ledger.confirm(pending['confirmation_id'],pending['fingerprint'])
    assert not list(tmp_path.glob('*.png')) and not list(tmp_path.glob('*.pdf'))
    ledger.close()


def test_ledger_rejects_symlink_and_unknown_record(tmp_path):
    target=tmp_path/'target.sqlite'
    target.write_bytes(b'')
    alias=tmp_path/'alias.sqlite'
    alias.symlink_to(target)
    with pytest.raises(ValueError,match='non-symlink'):
        ConfirmationLedger(alias)
    ledger=ConfirmationLedger(tmp_path/'messaging-confirmations.sqlite')
    with pytest.raises(ValueError,match='Unknown confirmation'):
        ledger.get('missing')
    ledger.close()


def test_simultaneous_pending_actions_share_one_atomic_record(tmp_path):
    path=tmp_path/'messaging-confirmations.sqlite'
    gate=Barrier(2,timeout=10)
    payload=request().model_dump()
    execution=dict(quantity=1,selected_counts=[21])
    def submit(_):
        ledger=ConfirmationLedger(path)
        try:
            gate.wait(timeout=10)
            return ledger.create_pending(payload,[21],9,'JOB_CONCURRENT',execution)
        finally:
            ledger.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        records=list(pool.map(submit,range(2)))
    assert records[0]==records[1]
    ledger=ConfirmationLedger(path)
    assert ledger.db.execute('SELECT COUNT(*) FROM confirmations').fetchone()[0]==1
    ledger.close()


def test_parallel_new_ledger_initialization_reaches_atomic_action(tmp_path):
    payload=request().model_dump()
    execution=dict(quantity=1,selected_counts=[21])
    for round_index in range(3):
        path=tmp_path/f'round-{round_index}.sqlite'
        gate=Barrier(8,timeout=10)
        def submit(_):
            ledger=ConfirmationLedger(path)
            try:
                gate.wait(timeout=10)
                return ledger.create_pending(payload,[21],round_index,'JOB_CONCURRENT',execution)
            finally:
                ledger.close()
        with ThreadPoolExecutor(max_workers=8) as pool:
            records=list(pool.map(submit,range(8)))
        assert all(record==records[0] for record in records)
        ledger=ConfirmationLedger(path)
        assert ledger.db.execute('SELECT COUNT(*) FROM confirmations').fetchone()[0]==1
        ledger.close()
